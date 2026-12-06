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

use super::*;
use std::sync::{Arc, Barrier};
// Test-only provider: never compiled into a normal release.
struct TestStore([u8;32]);
impl KeyStore for TestStore {
    fn id(&self) -> u8 { 42 }
    fn wrap(&self, _: &str, aad: &[u8], key: &[u8;32]) -> Result<Vec<u8>> {
        let nonce = random::<12>()?;
        Ok([nonce.as_slice(), encrypt(&self.0,&nonce,aad,key)?.as_slice()].concat())
    }
    fn unwrap(&self, _: &str, aad: &[u8], data: &[u8]) -> Result<Zeroizing<[u8;32]>> {
        if data.len() != 60 { return Err(Error::Format); }
        key32(decrypt(&self.0, data[..12].try_into().unwrap(), aad, &data[12..])?)
    }
}
fn setup() -> (tempfile::TempDir, SecureFile, TestStore) {
    let dir = tempfile::tempdir().unwrap();
    let lib = SecureFile::new(dir.path(), "com.example.tests").unwrap();
    (dir,lib,TestStore([11;32]))
}
#[test]
fn binary_empty_utf8_and_randomized_overwrite() {
    let (dir,lib,store) = setup();
    for data in [b"".as_slice(), b"\0\xff\x80", "hello 世界 🦀".as_bytes()] {
        lib.write_with(&store,"secret",data).unwrap();
        assert_eq!(lib.read_with(&store,"secret").unwrap().as_slice(),data);
        let first = fs::read(dir.path().join("secret")).unwrap();
        lib.write_with(&store,"secret",data).unwrap();
        assert_ne!(first,fs::read(dir.path().join("secret")).unwrap());
    }
    let raw = fs::read(dir.path().join("secret")).unwrap();
    assert!(!raw.windows(5).any(|w| w == b"hello"));
}
#[test]
fn tampering_truncation_and_wrong_key() {
    let (dir,lib,store) = setup();
    lib.write_with(&store,"secret",b"secret").unwrap();
    let p = dir.path().join("secret");
    let raw = fs::read(&p).unwrap();
    assert!(lib.read_with(&TestStore([12;32]),"secret").is_err());
    for i in 0..raw.len() {
        let mut bad = raw.clone(); bad[i] ^= 0x80; fs::write(&p,&bad).unwrap();
        assert!(lib.read_with(&store,"secret").is_err(),"tamper at {i}");
    }
    for n in 0..raw.len() {
        fs::write(&p,&raw[..n]).unwrap();
        assert!(lib.read_with(&store,"secret").is_err(),"truncation {n}");
    }
    let mut appended = raw; appended.push(0); fs::write(&p,appended).unwrap();
    assert!(lib.read_with(&store,"secret").is_err());
}
#[test]
fn filename_and_namespace_are_authenticated() {
    let (dir,lib,store) = setup();
    lib.write_with(&store,"a",b"secret").unwrap();
    fs::copy(dir.path().join("a"),dir.path().join("b")).unwrap();
    assert!(lib.read_with(&store,"b").is_err());
    let wrong = SecureFile::new(dir.path(),"other").unwrap();
    assert!(wrong.read_with(&store,"a").is_err());
}
#[test]
fn rejects_path_escape_and_reserved_components() {
    let (_dir,lib,store) = setup();
    for path in ["", "/abs", "../secret", "a/../secret", "a//b", "a/", "./a", "C:/test", "a\\b", "NUL", "com1.txt", "file.", "file ", "a\0b"] {
        assert!(matches!(lib.write_with(&store,path,b"x"),Err(Error::Invalid(_))),"{path}");
    }
}
#[cfg(unix)]
#[test]
fn rejects_symlinks() {
    let (dir,lib,store) = setup();
    let outside = tempfile::tempdir().unwrap();
    std::os::unix::fs::symlink(outside.path(),dir.path().join("link")).unwrap();
    assert!(lib.write_with(&store,"link/x",b"x").is_err());
    assert!(!outside.path().join("x").exists());
}
#[test]
fn concurrent_readers_writers_no_partial_plaintext() {
    let (_dir,lib,store) = setup();
    let lib = Arc::new(lib); let store = Arc::new(store);
    let start = Arc::new(Barrier::new(8));
    lib.write_with(&*store,"shared",&vec![1;4096]).unwrap();
    let threads: Vec<_> = (1..=8u8).map(|byte| {
        let lib=lib.clone(); let store=store.clone(); let start=start.clone();
        std::thread::spawn(move || {
            let data = vec![byte;4096];
            start.wait();
            for _ in 0..20 {
                retry_concurrent_io(|| lib.write_with(&*store,"shared",&data)).unwrap();
                let read = retry_concurrent_io(|| lib.read_with(&*store,"shared")).unwrap();
                assert_eq!(read.len(),4096); assert!(read.iter().all(|x| *x == read[0]));
                assert!((1..=8).contains(&read[0]));
            }
        })
    }).collect();
    for t in threads { t.join().unwrap(); }
    let read = lib.read_with(&*store,"shared").unwrap();
    assert_eq!(read.len(),4096); assert!(read.iter().all(|x| *x == read[0]));
    assert!((1..=8).contains(&read[0]));
}

// Windows can temporarily reject an atomic replacement while another thread
// accesses the same file. The public API returns these OS errors to callers;
// retry only here so the test checks complete payloads under contention.
fn retry_concurrent_io<T>(mut operation: impl FnMut() -> Result<T>) -> Result<T> {
    #[cfg(windows)]
    {
        use std::time::{Duration, Instant};
        let deadline = Instant::now() + Duration::from_secs(5);
        loop {
            match operation() {
                // ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION.
                Err(Error::Io(error)) if matches!(error.raw_os_error(), Some(5 | 32 | 33))
                    && Instant::now() < deadline => {
                        std::thread::sleep(Duration::from_millis(5));
                    }
                result => return result,
            }
        }
    }
    #[cfg(not(windows))]
    operation()
}
#[test]
fn known_aes_gcm_vector() {
    let tag = [0x53,0x0f,0x8a,0xfb,0xc7,0x45,0x36,0xb9,0xa9,0x63,0xb4,0xf1,0xc4,0xcb,0x73,0x8b];
    assert_eq!(encrypt(&[0;32],&[0;12],b"",b"").unwrap(),tag);
    assert!(decrypt(&[0;32],&[0;12],b"",&tag).unwrap().is_empty());
}
#[test]
fn rejects_over_limit() {
    let (_dir,lib,store) = setup();
    assert!(matches!(lib.write_with(&store,"x",&vec![0; MAX_FILE_BYTES+1]),Err(Error::TooLarge)));
}
#[cfg(not(any(target_os="windows",target_os="macos",target_os="ios",target_os="android")))]
#[test]
fn unsupported_platform_fails_closed() {
    let (dir,lib,_) = setup();
    assert!(matches!(lib.write_text("secret","secret"),Err(Error::Unsupported)));
    assert!(!dir.path().join("secret").exists());
}
