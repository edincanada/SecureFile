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

//! Stable C ABI. See include/securefile.h for pointer and ownership contracts.
use crate::{Error, Result, SecureFile, MAX_FILE_BYTES};
use std::{ffi::{c_char, CStr}, panic::{catch_unwind, AssertUnwindSafe}, ptr, slice};
use zeroize::Zeroize;

#[repr(C)]
pub struct SfBuffer { pub data: *mut u8, pub len: usize }
impl SfBuffer {
    fn empty() -> Self { Self { data: ptr::null_mut(), len: 0 } }
    fn from_vec(data: Vec<u8>) -> Self {
        if data.is_empty() { return Self::empty(); }
        let data = data.into_boxed_slice();
        let len = data.len();
        Self { data: Box::into_raw(data) as *mut u8, len }
    }
}
unsafe fn string<'a>(p: *const c_char) -> Result<&'a str> {
    if p.is_null() { return Err(Error::Invalid("null string")); }
    CStr::from_ptr(p).to_str().map_err(|_| Error::Invalid("expected UTF-8 string"))
}
fn boundary(err: *mut SfBuffer, f: impl FnOnce() -> Result<()>) -> i32 {
    if !err.is_null() { unsafe { ptr::write(err, SfBuffer::empty()); } }
    let result = catch_unwind(AssertUnwindSafe(f)).unwrap_or(Err(Error::Internal));
    match result {
        Ok(()) => 0,
        Err(e) => {
            if !err.is_null() { unsafe { ptr::write(err, SfBuffer::from_vec(e.to_string().into_bytes())); } }
            e.code()
        }
    }
}
#[no_mangle]
pub extern "C" fn sf_abi_version() -> u32 { 1 }
#[no_mangle]
pub unsafe extern "C" fn sf_read(root: *const c_char, namespace: *const c_char, path: *const c_char,
                                 out: *mut SfBuffer, err: *mut SfBuffer) -> i32 {
    if !out.is_null() && out == err { return 1; }
    if !out.is_null() { ptr::write(out, SfBuffer::empty()); }
    boundary(err, || {
        if out.is_null() { return Err(Error::Invalid("null output")); }
        let library = SecureFile::new(string(root)?, string(namespace)?)?;
        let mut plaintext = library.read_all(string(path)?)?;
        ptr::write(out, SfBuffer::from_vec(std::mem::take(&mut *plaintext)));
        Ok(())
    })
}
#[no_mangle]
pub unsafe extern "C" fn sf_write(root: *const c_char, namespace: *const c_char, path: *const c_char,
                                  data: *const u8, len: usize, err: *mut SfBuffer) -> i32 {
    boundary(err, || {
        if len > MAX_FILE_BYTES { return Err(Error::TooLarge); }
        let data = if len == 0 { &[] } else {
            if data.is_null() { return Err(Error::Invalid("null data")); }
            slice::from_raw_parts(data, len)
        };
        SecureFile::new(string(root)?, string(namespace)?)?.write_all(string(path)?, data)
    })
}
#[no_mangle]
pub unsafe extern "C" fn sf_buffer_free(buffer: SfBuffer) {
    if !buffer.data.is_null() {
        let mut data = Box::from_raw(ptr::slice_from_raw_parts_mut(buffer.data, buffer.len));
        data.as_mut().zeroize();
    }
}
