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

//! Authenticated, device/user-bound file encryption. See README for threat model.
use aes_gcm::{aead::{Aead, KeyInit, Payload}, Aes256Gcm, Nonce};
use std::{fmt, fs, io::{Read, Write}, path::{Path, PathBuf}};
use zeroize::{Zeroize, Zeroizing};

mod platform;
mod ffi;
#[cfg(any(target_os = "android", feature = "jvm"))]
mod java;

const MAGIC: &[u8; 8] = b"SFILE\x01\r\n";
const HEADER: usize = 8 + 1 + 4 + 12;
const MAX_WRAPPED: usize = 65536;
pub const MAX_FILE_BYTES: usize = 64 * 1024 * 1024;
const MAX_ENVELOPE: usize = HEADER + MAX_WRAPPED + MAX_FILE_BYTES + 16;

#[derive(Debug)]
pub enum Error {
    Invalid(&'static str), Io(std::io::Error), KeyStore(String), Authentication,
    Format, TooLarge, Utf8, Unsupported, Internal,
}
impl Error {
    pub fn code(&self) -> i32 {
        match self { Self::Invalid(_) => 1, Self::Io(_) => 2, Self::KeyStore(_) => 3,
            Self::Authentication => 4, Self::Format => 5, Self::TooLarge => 6,
            Self::Utf8 => 7, Self::Unsupported => 8, Self::Internal => 9 }
    }
}
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self { Self::Invalid(s) => write!(f,"invalid argument: {s}"),
            Self::Io(e) => write!(f,"file I/O: {e}"), Self::KeyStore(s) => write!(f,"keystore: {s}"),
            Self::Authentication => f.write_str("authentication failed"),
            Self::Format => f.write_str("invalid or unsupported encrypted file format"),
            Self::TooLarge => f.write_str("file exceeds size limit"), Self::Utf8 => f.write_str("plaintext is not UTF-8"),
            Self::Unsupported => f.write_str("no OS keystore backend on this target"),
            Self::Internal => f.write_str("internal error") }
    }
}
impl std::error::Error for Error {}
impl From<std::io::Error> for Error { fn from(e: std::io::Error) -> Self { Self::Io(e) } }
pub type Result<T> = std::result::Result<T, Error>;

// Only platform modules and unit tests implement this trait. No production software fallback.
trait KeyStore: Send + Sync {
    fn id(&self) -> u8;
    fn wrap(&self, namespace: &str, aad: &[u8], key: &[u8; 32]) -> Result<Vec<u8>>;
    fn unwrap(&self, namespace: &str, aad: &[u8], wrapped: &[u8]) -> Result<Zeroizing<[u8; 32]>>;
}
fn random<const N: usize>() -> Result<[u8; N]> {
    let mut bytes = [0; N];
    getrandom::getrandom(&mut bytes).map_err(|_| Error::Internal)?;
    Ok(bytes)
}
fn encrypt(key: &[u8; 32], nonce: &[u8; 12], aad: &[u8], data: &[u8]) -> Result<Vec<u8>> {
    let cipher = Aes256Gcm::new_from_slice(key).map_err(|_| Error::Internal)?;
    cipher.encrypt(Nonce::from_slice(nonce), Payload { msg: data, aad }).map_err(|_| Error::Internal)
}
fn decrypt(key: &[u8; 32], nonce: &[u8; 12], aad: &[u8], data: &[u8]) -> Result<Zeroizing<Vec<u8>>> {
    let cipher = Aes256Gcm::new_from_slice(key).map_err(|_| Error::Internal)?;
    cipher.decrypt(Nonce::from_slice(nonce), Payload { msg: data, aad }).map(Zeroizing::new).map_err(|_| Error::Authentication)
}
fn key32(mut data: Zeroizing<Vec<u8>>) -> Result<Zeroizing<[u8; 32]>> {
    if data.len() != 32 { return Err(Error::Authentication); }
    let mut key = Zeroizing::new([0u8; 32]);
    key.copy_from_slice(&data); data.zeroize(); Ok(key)
}
fn identity(namespace: &str, path: &str) -> Vec<u8> {
    // Unambiguous because namespace/path prohibit NUL.
    [b"SecureFile/v1\0".as_slice(), namespace.as_bytes(), b"\0", path.as_bytes()].concat()
}
fn purpose(aad: &[u8], suffix: &[u8]) -> Vec<u8> { [aad, b"\0", suffix].concat() }

/// Immutable and safe to share between threads. Root must be application-private.
#[derive(Clone, Debug)]
pub struct SecureFile { root: PathBuf, namespace: String }
impl SecureFile {
    pub fn new(root: impl AsRef<Path>, namespace: impl Into<String>) -> Result<Self> {
        let namespace = namespace.into();
        if namespace.is_empty() || namespace.len() > 160 || !namespace.bytes().all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b)) {
            return Err(Error::Invalid("namespace must contain 1-160 ASCII letters, digits, dots, underscores or hyphens"));
        }
        let root = root.as_ref();
        if !root.is_absolute() { return Err(Error::Invalid("root must be absolute")); }
        let root = fs::canonicalize(root)?;
        if !root.is_dir() { return Err(Error::Invalid("root must be an existing directory")); }
        Ok(Self { root, namespace })
    }
    /// Relative slash-separated path, exact spelling. Parent directories must exist.
    fn resolve(&self, relative: &str) -> Result<PathBuf> {
        if relative.is_empty() || relative.len() > 4096 { return Err(Error::Invalid("invalid relative path length")); }
        for part in relative.split('/') {
            let stem = part.split('.').next().unwrap_or("").to_ascii_uppercase();
            let reserved = matches!(stem.as_str(), "CON"|"PRN"|"AUX"|"NUL"|"CONIN$"|"CONOUT$") ||
                ((stem.starts_with("COM") || stem.starts_with("LPT")) && stem.chars().count() == 4 &&
                 stem.chars().last().is_some_and(|c| "0123456789\u{00b9}\u{00b2}\u{00b3}".contains(c)));
            if part.is_empty() || part == "." || part == ".." || part.ends_with('.') || part.ends_with(' ') || reserved ||
                part.chars().any(|c| c.is_control() || "\\:*?\"<>|".contains(c)) {
                return Err(Error::Invalid("unsafe or non-portable path component"));
            }
        }
        let mut path = self.root.clone();
        let mut components = relative.split('/').peekable();
        while let Some(part) = components.next() {
            path.push(part);
            match fs::symlink_metadata(&path) {
                Ok(m) => {
                    if m.file_type().is_symlink() { return Err(Error::Invalid("symlinks are not allowed")); }
                    #[cfg(windows)] { use std::os::windows::fs::MetadataExt; if m.file_attributes() & 0x400 != 0 { return Err(Error::Invalid("reparse points are not allowed")); } }
                    if components.peek().is_some() && !m.is_dir() { return Err(Error::Invalid("parent is not a directory")); }
                    if components.peek().is_none() && !m.is_file() { return Err(Error::Invalid("target is not a regular file")); }
                }
                Err(e) if e.kind() == std::io::ErrorKind::NotFound && components.peek().is_none() => {},
                Err(e) => return Err(e.into()),
            }
        }
        Ok(path)
    }
    pub fn write_all(&self, relative: &str, plaintext: &[u8]) -> Result<()> {
        self.write_with(&platform::Native, relative, plaintext)
    }
    pub fn read_all(&self, relative: &str) -> Result<Zeroizing<Vec<u8>>> {
        self.read_with(&platform::Native, relative)
    }
    pub fn write_text(&self, relative: &str, text: &str) -> Result<()> { self.write_all(relative, text.as_bytes()) }
    pub fn read_text(&self, relative: &str) -> Result<Zeroizing<String>> {
        let bytes = self.read_all(relative)?;
        let text = std::str::from_utf8(&bytes).map_err(|_| Error::Utf8)?;
        Ok(Zeroizing::new(text.to_owned()))
    }
    fn write_with(&self, store: &impl KeyStore, relative: &str, plaintext: &[u8]) -> Result<()> {
        if plaintext.len() > MAX_FILE_BYTES { return Err(Error::TooLarge); }
        let path = self.resolve(relative)?;
        let identity = identity(&self.namespace, relative);
        let key = Zeroizing::new(random::<32>()?);
        let nonce = random::<12>()?;
        let wrapped = store.wrap(&self.namespace, &purpose(&identity,b"wrap"), &key)?;
        if wrapped.is_empty() || wrapped.len() > MAX_WRAPPED { return Err(Error::Format); }
        let mut prefix = Vec::with_capacity(HEADER + wrapped.len());
        prefix.extend_from_slice(MAGIC); prefix.push(store.id());
        prefix.extend_from_slice(&(wrapped.len() as u32).to_be_bytes());
        prefix.extend_from_slice(&nonce); prefix.extend_from_slice(&wrapped);
        let aad = [purpose(&identity,b"payload").as_slice(), prefix.as_slice()].concat();
        let ciphertext = encrypt(&key, &nonce, &aad, plaintext)?;
        // Temp file is created exclusively in the destination directory; only ciphertext reaches disk.
        let parent = path.parent().ok_or(Error::Invalid("no parent"))?;
        let mut tmp = tempfile::NamedTempFile::new_in(parent)?;
        tmp.write_all(&prefix)?; tmp.write_all(&ciphertext)?; tmp.as_file().sync_all()?;
        tmp.persist(&path).map_err(|e| Error::Io(e.error))?;
        // File contents synced; directory entry crash durability is not promised.
        Ok(())
    }
    fn read_with(&self, store: &impl KeyStore, relative: &str) -> Result<Zeroizing<Vec<u8>>> {
        let path = self.resolve(relative)?;
        let mut raw = Vec::new();
        fs::File::open(path)?.take((MAX_ENVELOPE + 1) as u64).read_to_end(&mut raw)?;
        if raw.len() > MAX_ENVELOPE { return Err(Error::TooLarge); }
        if raw.len() < HEADER + 16 || &raw[..8] != MAGIC || raw[8] != store.id() { return Err(Error::Format); }
        let len = u32::from_be_bytes(raw[9..13].try_into().map_err(|_| Error::Format)?) as usize;
        if len == 0 || len > MAX_WRAPPED || raw.len() < HEADER + len + 16 { return Err(Error::Format); }
        let end = HEADER + len;
        if raw.len() - end - 16 > MAX_FILE_BYTES { return Err(Error::TooLarge); }
        let nonce: &[u8;12] = raw[13..25].try_into().map_err(|_| Error::Format)?;
        let identity = identity(&self.namespace, relative);
        let key = store.unwrap(&self.namespace, &purpose(&identity,b"wrap"), &raw[HEADER..end])?;
        let aad = [purpose(&identity,b"payload").as_slice(), &raw[..end]].concat();
        decrypt(&key, nonce, &aad, &raw[end..])
    }
}

#[cfg(test)]
mod tests;
