<!--
Copyright 2026 Ed Arvelaez

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
-->

# SecureFile 0.1.0

Licensed under the [Apache License, Version 2.0](LICENSE).

A source implementation of a Rust library for authenticated, OS-backed encrypted files. Applications use ordinary relative filenames and plaintext bytes or UTF-8 text; they never supply encryption keys. **Prototype / not security audited.** The Rust and native target builds have not been run in the delivery environment (see VALIDATION.md). Do not ship sensitive production data before building, testing and reviewing on your intended platforms.

## Quick start

Create an absolute, application-private directory and any required parent directories before calling the library. Use a stable reverse-DNS namespace unique to your app and storage purpose. The namespace is an identifier, not a secret. All bindings use the same file format and can interoperate inside the same app, OS identity and namespace.

```rust
use securefile::SecureFile;
let root = std::path::Path::new("/absolute/app/private/files");
std::fs::create_dir_all(root.join("relative"))?;
let lib = SecureFile::new(root, "com.example.app")?;
lib.write_text("relative/encrypted_filename.encrypted.txt", "secret")?;
let all_contents = lib.read_text("relative/encrypted_filename.encrypted.txt")?;
```

Rust `read_all`/`write_all` handle bytes; `read_text`/`write_text` handle UTF-8. Rust read results use `Zeroizing` for best-effort memory cleanup. The C++ `readAll` returns `std::string` containing raw bytes; Java, Kotlin and C# text methods validate UTF-8. All bindings have explicit binary operations. A zero-length file is supported. The whole-file limit is 64 MiB per operation; no streaming API in v1.

## Bindings and example use

### C++ (C++11 or newer)

```cpp
#include "securefile.hpp"
SecureFile libraryIns(applicationDataDirectory, "com.example.app");
libraryIns.writeAll("relative/encrypted_filename.encrypted.txt", "secret");
std::string allContents = libraryIns.readAll("relative/encrypted_filename.encrypted.txt");
```

Add `include/` and `bindings/cpp/` to the include path. Link the Rust shared library/import library, or on iOS the static library in the XCFramework. On Windows/MSVC use `securefile.dll.lib` (check actual Cargo output) and ship `securefile.dll`; on macOS use `-L target/release -lsecurefile` and configure rpath or embed/sign the dylib. Android C++ must first initialize the Android Java bridge in the app's process; link the ABI-specific `libsecurefile.so` from the AAR. `SecureFileError` carries an integer code. The C header also exposes a handle-free C ABI; see ownership contract in `include/securefile.h`.

### Java (Android and desktop JVM)

```java
// Android only, before any access (also needed by native C++/C# callers):
AndroidKeyStoreBridge.initialize(context.getApplicationContext());
// Create parent directory under the no-backup directory first.
File root = context.getNoBackupFilesDir();
new File(root, "relative").mkdirs();
io.securefile.SecureFile libraryIns = new io.securefile.SecureFile(
    root.getAbsolutePath(), "com.example.app");
libraryIns.writeAll("relative/encrypted_filename.encrypted.txt", "secret");
String allContents = libraryIns.readAll("relative/encrypted_filename.encrypted.txt");
```

On macOS/Windows, omit Android initialization and use a suitable private absolute path. Compile the Java sources or package the JAR as below. The Java classes load the Rust native library through `System.loadLibrary("securefile")`; desktop builds must enable `jvm`. `SecureFileException` carries the native status code in its message. There is no standard Java/JVM runtime on iOS; this package does not claim native Java iOS support.

### Kotlin/JVM (Android, macOS and Windows)

```kotlin
// Android only: io.securefile.AndroidKeyStoreBridge.initialize(applicationContext)
val libraryIns = io.securefile.kotlin.SecureFile(rootPath, "com.example.app")
libraryIns.writeAll("relative/encrypted_filename.encrypted.txt", "secret")
val allContents = libraryIns.readAll("relative/encrypted_filename.encrypted.txt")
```

Include `bindings/kotlin/SecureFile.kt` with the Java/JNI binding. Kotlin can also use the Java class directly.

### Kotlin/Native (iOS, macOS, Windows)

Source in `bindings/kotlin-native/`. Set up a Kotlin Multiplatform native target's cinterop named `securefile` with `securefile.def`, include directory `include/`, and linker search path `-L` pointing to the Rust static library for that exact target. For example on iOS arm64 use `target/aarch64-apple-ios/release`; simulator arm64 uses `target/aarch64-apple-ios-sim/release`. Add `SecureFile.kt` to the corresponding native source set. Example Gradle snippet inside a native target configuration (paths relative to your Gradle root; configure each target):

```kotlin
compilations.getByName("main").cinterops.create("securefile") {
    definitionFile.set(project.file("securefile/bindings/kotlin-native/securefile.def"))
    includeDirs(project.file("securefile/include"))
}
binaries.all {
    linkerOpts("-L${project.file("securefile/target/aarch64-apple-ios/release").absolutePath}")
}
```

Use `io.securefile.native.SecureFile(rootPath, "com.example.app")` with the same methods as Kotlin/JVM. For Windows Kotlin/Native (MinGW), prefer the Rust `x86_64-pc-windows-gnu` target and matching GNU toolchain. Resolve any additional Rust static native linker dependencies reported by `cargo rustc --release --target <target> -- --print native-static-libs`. Kotlin/Native build integration is supplied as source/configuration, not a compiled KLIB or independently verified Gradle project.

### C# (.NET 8+, MAUI/native integration)

```csharp
using SecureFileLib;
var libraryIns = new SecureFile(applicationDataDirectory, "com.example.app");
libraryIns.WriteAll("relative/encrypted_filename.encrypted.txt", "secret");
string allContents = libraryIns.ReadAll("relative/encrypted_filename.encrypted.txt");
```

Include `bindings/csharp/SecureFile.cs` or reference its desktop project. Place native DLL/dylib in the native search path for Windows/macOS. For .NET Android, include the AAR in a Java binding project, call the generated Java binding for `AndroidKeyStoreBridge.initialize(Context)` with the application context, and package matching native `.so` files (avoid duplicate packaging); then P/Invoke uses `securefile`. For .NET iOS, include the XCFramework as a `NativeReference` with static kind, force load as needed and Security/CoreFoundation frameworks, and compile the C# source in the iOS-targeted project so `IOS`/`__IOS__` selects `__Internal`. These mobile host-project wiring steps are not a finished NuGet or MAUI package.

## Supported targets and key security

| OS | Backend | Scope and minimum target |
|---|---|---|
| Android | AndroidKeyStore AES-256-GCM wrapping key | App UID, API 23+; hardware-backed when available, not required; initialize per process |
| iOS | Keychain generic-password item for random AES wrapping key | App's authorized Keychain access group, iOS 13+; device-only, after first unlock |
| macOS | Data Protection Keychain, same wrapping design | Signed/provisioned host with correct Keychain access; macOS 10.15+ (arm64 11+) |
| Windows | CryptProtectData / CryptUnprotectData (DPAPI) | Current Windows user, normally machine-bound; Windows 10/11 with matching Rust target |

Windows DPAPI is user-scoped, NOT app-scoped or guaranteed TPM-backed. Other code running as the same Windows user may be able to decrypt if it has the file and namespace/path. Apple Keychain stores a retrievable symmetric key; it is not a non-exportable Secure Enclave key. Android wrapping key is non-exportable via ordinary keystore APIs but may be software-backed on some devices. No hardware-only mode is offered. All OS calls fail closed, without a disk/software fallback. Linux supports unit testing of the format with an explicitly test-only provider, not production encryption. Android/iOS apps must keep files inside their application sandbox.

## Releases and consumer setup

Use [`scripts/release.py`](scripts/release.py) to prepare versioned native/binding archives and upload them to a draft release in [edincanada/SecureFile-Release](https://github.com/edincanada/SecureFile-Release). See [RELEASING.md](RELEASING.md) for fine-grained token permissions, secure token setup, platform builds and publication. Release preparation requires a clean committed source revision and a reviewed, committed `Cargo.lock`. The **Release library** Actions workflow builds and publishes all platform archives when you push a source tag such as `release-0.1.0` matching Cargo.toml; re-pushing that tag replaces the existing mutable release of the same version after full CI passes. Manual runs create a draft and offer an explicit replacement option. It uses the source repository secret `SECUREFILE_RELEASE_TOKEN` only for uploading/publishing to the destination repository, where the release tag is `v0.1.0`.

Consumers should follow [CONSUMING.md](CONSUMING.md) to pin/download a version, verify checksums, and configure Rust, C/C++, C#, Java, Kotlin/JVM or Kotlin/Native. Archives include native payloads and binding sources; GitHub Releases is not a NuGet/Maven feed. Platform availability depends on the assets actually published for each version.

## Build from source

Use current stable Rust, Cargo and target SDK/toolchains; the edition is 2021. Direct dependency versions in Cargo.toml specify compatible releases; the generated `Cargo.lock` pins the selected dependency graph for release builds. Keep it committed and update it intentionally when needed. Native binaries are produced by the build/release tooling; review/audit dependencies before release.

### Shared scripts and VS Code tasks

`scripts/dev.py` is the shared entry point used by VS Code and GitHub Actions. It requires Python 3.10+ and uses only the Python standard library. In the commands below, use `python` on Windows or `python3` on macOS/Linux. Paths are resolved from the script location, so it can also be invoked by absolute path from another working directory. Commands stop and return a nonzero exit code when a tool fails.

In VS Code, press **Ctrl+Shift+P**, select **Tasks: Run Task**, then choose a **SecureFile:** task. On macOS the Command Palette shortcut is **Cmd+Shift+P**. Build, unit test, all host tests, coverage, Android device tests and tool setup each have named tasks in `.vscode/tasks.json`. **Ctrl+Shift+B** runs the default host release build; **Tasks: Run Test Task** offers the test tasks. The tasks use `python` on Windows and `python3` elsewhere; that executable must be on VS Code's PATH.

| Action | Command after `python scripts/dev.py` | Output / scope |
|---|---|---|
| Host release build | `build` | Native library under `target/release`, with JVM support |
| Windows release build | `build --platform windows` | Requires Windows, Visual Studio C++ tools and Windows SDK |
| macOS release build | `build --platform macos` | Requires macOS and Xcode Command Line Tools |
| Android native build | `build --platform android` | Four ABI libraries under `bindings/android/src/main/jniLibs` |
| Android AAR | `build --platform android --package` | Also runs Gradle; AAR under `bindings/android/build/outputs/aar` |
| iOS XCFramework | `build --platform ios` | Requires macOS/full Xcode; `dist/ios/SecureFile.xcframework` |
| Linux release build | `build --platform linux` | Test host only; no production encryption backend |
| Rust unit tests | `test --unit` | Library unit tests on the current host, all features enabled |
| All host Rust tests | `test` | Unit/integration tests and example compilation, all features enabled |
| Host Rust coverage | `coverage` | Runs all host tests; summary, LCOV and HTML under `coverage/` |
| Android integration tests | `test-android` | Builds native libraries, then runs Gradle instrumentation tests on an attached device/emulator |

Run `python scripts/dev.py --help` for the command list. `setup --coverage` installs `llvm-tools-preview` and `cargo-llvm-cov`; `setup --platform android` installs the four Rust targets and `cargo-ndk`; `setup --platform ios` installs the three Apple Rust targets. Setup requires an existing Rust/rustup installation and network access. It does not install system SDKs, compilers, Java or Gradle. Desktop builds use the installed Rust toolchain's native architecture; these scripts do not cross-compile Windows/macOS desktop builds from another OS.

Rust test and coverage commands execute on the desktop host. Windows includes the real DPAPI integration test; Apple Keychain testing still requires the signed host and opt-in described below. Android device tests require the Android SDK/NDK, JDK 17, Gradle 8.9 and a connected device/emulator. No iOS simulator/device test runner is provided. An iOS build does not establish runtime or Keychain validation.

**Windows** (Developer PowerShell, Visual Studio C++ build tools and Windows SDK):

```powershell
python scripts/dev.py build --platform windows
python scripts/dev.py test
# DLL and static/import libraries under target/release
```

**macOS** (Xcode Command Line Tools and Apple signing/provisioning):

```bash
export MACOSX_DEPLOYMENT_TARGET=11.0
python3 scripts/dev.py build --platform macos
python3 scripts/dev.py test
# libsecurefile.dylib / libsecurefile.a under target/release
```

The Keychain is accessed using `kSecUseDataProtectionKeychain`; set the host app's signing identity/entitlements and access group according to Apple. A bare unsigned CLI or JVM host can receive an entitlement error; package a suitably signed host/launcher. The library intentionally does not fall back to an older Keychain. Keep the same authorized access group across app upgrades. To run the Apple integration test, set `SECUREFILE_TEST_KEYCHAIN=1` in a correctly signed test host. Merely passing desktop CI without this opt-in does not validate Keychain.

**Desktop JVM** (after native build, JDK installed; Unix syntax):

```bash
mkdir -p dist/java/classes
javac -d dist/java/classes bindings/java/src/main/java/io/securefile/*.java
jar cf dist/java/securefile.jar -C dist/java/classes .
# run your application with -Djava.library.path=/absolute/path/to/target/release
```

**Android** (JDK 17, Android SDK 35, NDK, Gradle 8.9, cargo-ndk; set `ANDROID_NDK_HOME` if required):

```bash
python3 scripts/dev.py setup --platform android
python3 scripts/dev.py build --platform android --package
# bindings/android/build/outputs/aar/securefile-android-release.aar
# Use `python` instead of `python3` on Windows.
# Optional, with an attached device or emulator:
python3 scripts/dev.py test-android
```

Include AAR in app (e.g. `implementation(files("libs/securefile-android-release.aar"))`). Initialize `AndroidKeyStoreBridge` once in each process, ideally in `Application.onCreate`. All processes must use the same normal application storage context (not mixed credential/device-protected contexts). The bridge serializes alias creation using a process-local monitor and an OS lock file in the app's no-backup directory. Do not delete or replace the lock file during use. Android's JVM attachment is handled by Rust, including native worker threads. The AAR contains shrinker keep rules for JNI-reflected methods. Exclude encrypted data from backups unless your app explicitly handles key loss, since Android Keystore keys are generally not restored with app files.

**iOS** (macOS with full Xcode, SDK and Rust):

```bash
python3 scripts/dev.py setup --platform ios
python3 scripts/dev.py build --platform ios
```

Add `dist/ios/SecureFile.xcframework` to the app (static; do not embed as a dynamic framework), link `Security.framework` and `CoreFoundation.framework`, and include `securefile.hpp` for C++ or use the C interface. The host app must have valid Keychain signing/access-group entitlements. Run on a real device for security testing; simulator behavior is not a hardware guarantee.

## Encryption envelope (version 1)

Each write generates a new random 32-byte data-encryption key (DEK) and 12-byte nonce using the OS random source. The platform protects the DEK, the Rust core encrypts content with AES-256-GCM (128-bit authentication tag), and the output contains:

```
8 bytes     magic: 53 46 49 4c 45 01 0d 0a
1 byte      backend: 1 Apple, 2 Windows, 3 Android
4 bytes     wrapped-key length, big endian
12 bytes    payload nonce
N bytes     wrapped DEK (maximum 65536 bytes)
M bytes     payload ciphertext
16 bytes    payload GCM authentication tag
```

On Apple/Android the wrapped DEK is a 12-byte wrapping nonce plus AES-GCM ciphertext/tag (60 bytes total); on Windows the wrapped DEK is a DPAPI blob. The identity bytes are `SecureFile/v1` + NUL + namespace + NUL + exact relative path (UTF-8). Wrapping AAD / DPAPI optional entropy = identity + NUL + `wrap`. Payload AAD = identity + NUL + `payload` + complete envelope prefix (including wrapped key). The authenticated header makes undetected modification impractical. No plaintext is written by the library, not even to a temporary file. Reads obtain the key from the wrapper and authenticate before returning plaintext. A wrong key, corrupt header or data, missing key or wrong namespace/path produces an error, never unverified plaintext.

The relative path is authenticated, not used as a secret or directly transformed into an encryption key. Renames, case changes, Unicode-normalization changes or moves to a different relative path require decrypt/re-encrypt; there is no rename API. On case-insensitive filesystems, use one exact spelling for each file: a different spelling on write may replace the same physical file and invalidate the old spelling. Moving the entire root without changing relative paths and security identity is supported in principle. The root path is intentionally not bound. This is a device/user-bound format, not a portable file-sharing encryption scheme.

## Concurrency and file-system assumptions

- Immutable Rust and binding instances are shareable across threads. Callers must not mutate input buffers during calls. Each call has independent cipher state; no mutable plaintext cache.
- A write creates an exclusive temporary file in the destination directory, writes and syncs ciphertext, then atomically replaces the target using `tempfile::persist`. On normal local filesystems, a racing read observes the old or new complete envelope; simultaneous writes are last successful replacement wins. There is no read-modify-write transaction, compare-and-swap, or guaranteed multi-file ordering. OS sharing/access errors are returned to the caller.
- The file's contents are synced before replacement. Parent-directory sync/power-loss durability is not promised. Do not use on network filesystems without validating atomic replacement semantics.
- Reject absolute filenames, traversal, empty components, obvious Windows reserved names, control characters, symlinks and reparse points. The root and all ancestors must be trusted and app-private, not writable by adversaries; path validation is not race-proof against hostile concurrent directory/symlink swaps, mount changes, aliases, or hard links. Parent directories must already exist; the library does not create them. Do not use a shared public folder as a root.
- Apple first-key creation handles `errSecDuplicateItem` without replacing an existing key. Android serializes first-key creation across cooperating processes; Windows DPAPI needs no separate app wrapping-key creation.

## Key lifecycle and limitations

- Each new namespace creates a wrapping key only on first write (Apple/Android); reads never create keys. Windows uses OS-managed DPAPI keys. File deletion removes the wrapped DEK with the file; no per-file keystore records to clean up.
- Lost wrapping keys, inaccessible keychain, invalidated Android aliases, app reinstallation, user credential recovery/reset, or restore to another device can make data unreadable. Some Apple Keychain items may survive uninstall; do not rely on survival or deletion. No key export, recovery, cloud synchronization, wrapping-key rotation, or migration API in v1. If rotation is needed, plan a versioned namespace/key ID and explicit decrypt/re-encrypt before retiring the old key; avoid deleting active keys.
- Random 96-bit AES-GCM wrapping nonces are designed for ordinary file-write workloads. Do not exceed 2^32 wrapping operations per namespace key; rotate much earlier as appropriate to risk and volume. The implementation does not enforce or persist a wrap-operation counter. Each payload key is used once.
- Protects at-rest file contents against attackers without access to the required OS key context. Does not protect plaintext in RAM, a compromised app or unlocked authorized user/process, screenshots, logs, file names, lengths, timestamps, deletion, or replay of an older valid ciphertext at the same path. Best-effort wiping is not guaranteed for all copies, managed strings, OS buffers, swap, or crash dumps. Existing plaintext files and old backups are not securely erased by overwriting.
- No production review, FIPS validation or side-channel audit. Run `cargo audit`, independent security review, and real-device/OS integration and failure tests before deployment. Upgrade dependencies based on audit results. Keep recovery and data-loss policy explicit.

## Tests and source layout

### Continuous integration and coverage

The `Native build, tests and coverage` GitHub Actions workflow runs on pushes to `develop`, on manual dispatch, and as a reusable workflow called by **Release library** for `release-*` tags. Feature-branch pushes and pull-request updates do not trigger it. The release workflow validates the source, runs this full CI on the tagged commit, then waits for it to pass before building release packages and publishing. The tag path includes every develop CI job plus release packaging/publication; both paths share the same CI definition. Its Linux, macOS and Windows jobs validate the developer scripts, run `python scripts/dev.py setup --coverage`, run `python scripts/dev.py coverage`, then run `python scripts/dev.py build --platform host`. Coverage executes Rust unit and integration tests with all features and all targets through `cargo-llvm-cov`. Test failures fail the job. The iOS and Android jobs use the same script's platform-specific setup/build commands; they do not run mobile tests or package an Android AAR.

Each desktop job publishes a coverage table in the workflow run summary and a `rust-coverage-<runner>` artifact containing `summary.txt`, `lcov.info` and an HTML report under `html/` (open `html/index.html`). Reports measure production Rust sources, excluding test code and `build.rs`; they do not measure the C platform shims or language bindings. Results are separate per OS because each compiles a different backend. Linux exercises the test provider, Windows also runs the real DPAPI integration test, and Apple Keychain integration is skipped unless explicitly enabled in a correctly signed host. No minimum coverage percentage is enforced yet.

To collect equivalent coverage locally with Rust installed:

```sh
python scripts/dev.py setup --coverage
python scripts/dev.py coverage
```

Use `python3` on macOS/Linux. Local and CI coverage use identical source exclusions and report formats. Each run clears old instrumented build data first. To test the developer scripts themselves without Rust or platform SDKs, run `python -m unittest discover -s scripts/tests -v` (also available as a VS Code task). Workflow configuration does not establish a passing build or a measured coverage percentage until it has run successfully.

`cargo test --all-features` runs test-only crypto-format tests (roundtrip, binary/empty input, known-answer vector, tampering, truncation, wrong namespace/key/path, traversal, concurrent reads/writes and size bounds) plus a real Windows DPAPI test; Apple test is opt-in as described. Android instrumentation test checks the real provider. `.github/workflows/ci.yml` defines proposed desktop tests and mobile builds, not executed here. See `VALIDATION.md` for actual verification.

- `src/lib.rs`: shared Rust core and public API
- `src/platform.rs`, `platform/`: OS key providers
- `src/ffi.rs`, `include/securefile.h`: native ABI and memory ownership
- `src/java.rs`, `bindings/`: language wrappers, Android bridge, build config
- `src/tests.rs`, `tests/`: unit, integration and wrapper smoke tests

Platform references: [Android Keystore](https://developer.android.com/reference/android/security/keystore/KeyGenParameterSpec), [Apple Data Protection Keychain](https://developer.apple.com/documentation/security/ksecusedataprotectionkeychain), [Apple device-only accessibility](https://developer.apple.com/documentation/security/ksecattraccessibleafterfirstunlockthisdeviceonly), [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata), [RustCrypto AES-GCM](https://docs.rs/aes-gcm/0.10.3/aes_gcm/), [tempfile atomic persist](https://docs.rs/tempfile/latest/tempfile/struct.NamedTempFile.html#method.persist).
