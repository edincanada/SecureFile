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
