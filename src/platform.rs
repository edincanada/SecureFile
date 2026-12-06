/*
 * Copyright 2026 Ed Arvelaez
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

use crate::{Error, KeyStore, Result};
use zeroize::Zeroizing;
pub(crate) struct Native;

#[cfg(any(target_os = "macos", target_os = "ios"))]
mod imp {
    use super::*;
    use crate::{decrypt, encrypt, key32, random};
    use std::ffi::{c_char, CString};
    extern "C" {
        fn sf_apple_master(service: *const c_char, candidate: *const u8, create: i32, out: *mut u8) -> i32;
    }
    fn master(namespace: &str, create: bool) -> Result<Zeroizing<[u8;32]>> {
        let service = CString::new(format!("io.securefile.v1.{namespace}")).map_err(|_| Error::Internal)?;
        let candidate = Zeroizing::new(if create { random::<32>()? } else { [0;32] });
        let mut key = Zeroizing::new([0;32]);
        let status = unsafe { sf_apple_master(service.as_ptr(), candidate.as_ptr(), i32::from(create), key.as_mut_ptr()) };
        if status != 0 { return Err(Error::KeyStore(format!("Apple Keychain OSStatus {status}"))); }
        Ok(key)
    }
    impl KeyStore for Native {
        fn id(&self) -> u8 { 1 }
        fn wrap(&self, ns: &str, aad: &[u8], key: &[u8;32]) -> Result<Vec<u8>> {
            let master = master(ns,true)?;
            let nonce = random::<12>()?;
            Ok([nonce.as_slice(), encrypt(&master,&nonce,aad,key)?.as_slice()].concat())
        }
        fn unwrap(&self, ns: &str, aad: &[u8], data: &[u8]) -> Result<Zeroizing<[u8;32]>> {
            if data.len() != 60 { return Err(Error::Format); }
            let master = master(ns,false)?;
            key32(decrypt(&master, data[..12].try_into().map_err(|_| Error::Format)?, aad, &data[12..])?)
        }
    }
}

#[cfg(target_os = "windows")]
mod imp {
    use super::*;
    use crate::{key32, MAX_WRAPPED};
    extern "C" {
        fn sf_win_dpapi(protect: i32, data: *const u8, len: u32, entropy: *const u8, entropy_len: u32,
                        output: *mut u8, capacity: u32, written: *mut u32) -> u32;
    }
    fn dpapi(protect: bool, data: &[u8], aad: &[u8]) -> Result<Zeroizing<Vec<u8>>> {
        let mut out = Zeroizing::new(vec![0u8; MAX_WRAPPED]);
        let mut len = 0;
        let status = unsafe { sf_win_dpapi(i32::from(protect), data.as_ptr(), data.len() as u32,
            aad.as_ptr(), aad.len() as u32, out.as_mut_ptr(), out.len() as u32, &mut len) };
        if status != 0 { return Err(Error::KeyStore(format!("Windows DPAPI error {status}"))); }
        if len as usize > out.len() { return Err(Error::Internal); }
        out.truncate(len as usize); Ok(out)
    }
    impl KeyStore for Native {
        fn id(&self) -> u8 { 2 }
        fn wrap(&self, _: &str, aad: &[u8], key: &[u8;32]) -> Result<Vec<u8>> { Ok(dpapi(true,key,aad)?.to_vec()) }
        fn unwrap(&self, _: &str, aad: &[u8], data: &[u8]) -> Result<Zeroizing<[u8;32]>> { key32(dpapi(false,data,aad)?) }
    }
}

#[cfg(target_os = "android")]
pub(crate) mod android {
    use super::*;
    use crate::key32;
    use jni::{JNIEnv, JavaVM, objects::{GlobalRef, JByteArray, JClass, JObject, JValue}};
    use std::sync::OnceLock;
    struct Bridge { vm: JavaVM, class: GlobalRef }
    static BRIDGE: OnceLock<Bridge> = OnceLock::new();
    pub(crate) fn init(env: &mut JNIEnv, class: &JClass) -> jni::errors::Result<()> {
        if BRIDGE.get().is_some() { return Ok(()); }
        let bridge = Bridge { vm: env.get_java_vm()?, class: env.new_global_ref(class)? };
        let _ = BRIDGE.set(bridge); Ok(())
    }
    fn call(method: &str, ns: &str, aad: &[u8], data: &[u8]) -> Result<Zeroizing<Vec<u8>>> {
        let bridge = BRIDGE.get().ok_or_else(|| Error::KeyStore("call AndroidKeyStoreBridge.initialize(context) first".into()))?;
        let fail = |_: jni::errors::Error| Error::KeyStore("Android Keystore JNI operation failed".into());
        let mut env = bridge.vm.attach_current_thread().map_err(fail)?;
        let result = env.with_local_frame(16, |env| -> jni::errors::Result<Zeroizing<Vec<u8>>> {
            let ns = env.new_string(ns)?;
            let aad = env.byte_array_from_slice(aad)?;
            let input = env.byte_array_from_slice(data)?;
            let class: &JClass = bridge.class.as_obj().into();
            let result = env.call_static_method(class, method, "(Ljava/lang/String;[B[B)[B", &[
                JValue::Object(ns.as_ref()), JValue::Object(aad.as_ref()), JValue::Object(input.as_ref())]);
            // On wrap, Java also clears its input in a finally block.
            let obj: JObject = result?.l()?;
            let output = JByteArray::from(obj);
            let bytes = Zeroizing::new(env.convert_byte_array(&output)?);
            if method == "unwrap" { env.set_byte_array_region(&output, 0, &vec![0i8;bytes.len()])?; }
            Ok(bytes)
        });
        if env.exception_check().unwrap_or(false) { let _ = env.exception_clear(); }
        result.map_err(fail)
    }
    impl KeyStore for Native {
        fn id(&self) -> u8 { 3 }
        fn wrap(&self, ns: &str, aad: &[u8], key: &[u8;32]) -> Result<Vec<u8>> { Ok(call("wrap",ns,aad,key)?.to_vec()) }
        fn unwrap(&self, ns: &str, aad: &[u8], data: &[u8]) -> Result<Zeroizing<[u8;32]>> {
            if data.len() != 60 { return Err(Error::Format); }
            key32(call("unwrap",ns,aad,data)?)
        }
    }
}

#[cfg(not(any(target_os = "macos", target_os = "ios", target_os = "windows", target_os = "android")))]
impl KeyStore for Native {
    fn id(&self) -> u8 { 255 }
    fn wrap(&self, _: &str, _: &[u8], _: &[u8;32]) -> Result<Vec<u8>> { Err(Error::Unsupported) }
    fn unwrap(&self, _: &str, _: &[u8], _: &[u8]) -> Result<Zeroizing<[u8;32]>> { Err(Error::Unsupported) }
}
