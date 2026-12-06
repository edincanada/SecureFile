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

#[cfg(any(target_os="windows",target_os="macos",target_os="ios"))]
#[test]
fn real_os_keystore_roundtrip() {
    if !cfg!(target_os="windows") && std::env::var_os("SECUREFILE_TEST_KEYCHAIN").is_none() { return; }
    let dir = tempfile::tempdir().unwrap();
    let lib = securefile::SecureFile::new(dir.path(),"io.securefile.integration-test").unwrap();
    lib.write_text("a.encrypted.txt","private data 世界").unwrap();
    let reopened = securefile::SecureFile::new(dir.path(),"io.securefile.integration-test").unwrap();
    assert_eq!(reopened.read_text("a.encrypted.txt").unwrap().as_str(),"private data 世界");
    let raw = std::fs::read(dir.path().join("a.encrypted.txt")).unwrap();
    assert!(!raw.windows(12).any(|w| w == b"private data"));
    std::fs::copy(dir.path().join("a.encrypted.txt"),dir.path().join("b")).unwrap();
    assert!(reopened.read_all("b").is_err());
}
