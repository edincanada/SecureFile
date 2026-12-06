use crate::{Error, Result, SecureFile, MAX_FILE_BYTES};
use jni::{JNIEnv, objects::{JByteArray, JClass, JString}, sys::jbyteArray};
use std::{panic::{catch_unwind, AssertUnwindSafe}, ptr};
use zeroize::Zeroizing;

fn jni_err(_: jni::errors::Error) -> Error { Error::Internal }
fn text(env: &mut JNIEnv, value: &JString) -> Result<String> {
    if value.is_null() { return Err(Error::Invalid("null string")); }
    Ok(env.get_string(value).map_err(jni_err)?.into())
}
fn library(env: &mut JNIEnv, root: &JString, namespace: &JString) -> Result<SecureFile> {
    let root = text(env, root)?;
    let namespace = text(env, namespace)?;
    SecureFile::new(root, namespace)
}
fn report(env: &mut JNIEnv, e: Error) {
    if !env.exception_check().unwrap_or(true) {
        let _ = env.throw_new("io/securefile/SecureFileException", format!("[{}] {}", e.code(), e));
    }
}
#[no_mangle]
pub extern "system" fn Java_io_securefile_SecureFile_nativeRead(mut env: JNIEnv, _class: JClass,
    root: JString, namespace: JString, path: JString) -> jbyteArray {
    let result = catch_unwind(AssertUnwindSafe(|| -> Result<jbyteArray> {
        let library = library(&mut env, &root, &namespace)?;
        let path = text(&mut env, &path)?;
        let data = library.read_all(&path)?;
        Ok(env.byte_array_from_slice(&data).map_err(jni_err)?.into_raw())
    })).unwrap_or(Err(Error::Internal));
    match result { Ok(array) => array, Err(e) => { report(&mut env,e); ptr::null_mut() } }
}
#[no_mangle]
pub extern "system" fn Java_io_securefile_SecureFile_nativeWrite(mut env: JNIEnv, _class: JClass,
    root: JString, namespace: JString, path: JString, data: JByteArray) {
    let result = catch_unwind(AssertUnwindSafe(|| -> Result<()> {
        if data.is_null() { return Err(Error::Invalid("null data")); }
        if env.get_array_length(&data).map_err(jni_err)? as usize > MAX_FILE_BYTES { return Err(Error::TooLarge); }
        let library = library(&mut env, &root, &namespace)?;
        let path = text(&mut env, &path)?;
        let bytes = Zeroizing::new(env.convert_byte_array(&data).map_err(jni_err)?);
        library.write_all(&path, &bytes)
    })).unwrap_or(Err(Error::Internal));
    if let Err(e) = result { report(&mut env,e); }
}
#[cfg(target_os = "android")]
#[no_mangle]
pub extern "system" fn Java_io_securefile_AndroidKeyStoreBridge_nativeInit(mut env: JNIEnv, class: JClass) {
    let result = catch_unwind(AssertUnwindSafe(|| crate::platform::android::init(&mut env, &class).map_err(jni_err)))
        .unwrap_or(Err(Error::Internal));
    if let Err(e) = result { report(&mut env,e); }
}
