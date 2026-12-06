<!-- Copyright 2026 Ed Arvelaez. Licensed under the Apache License, Version 2.0; see LICENSE. -->

# Consuming a SecureFile release

Releases live at [edincanada/SecureFile-Release](https://github.com/edincanada/SecureFile-Release/releases). Select a published version and the archive for your OS, architecture and toolchain. **Prototype / not security audited:** read the security and key-lifecycle limits in [README.md](README.md) before deployment.

## Pin and download a release

GitHub Releases is an asset host. Adding this repository as a Git remote, Cargo Git dependency, NuGet feed or Gradle Maven repository does not install these assets. Download and extract a pinned release during dependency setup, then reference its native files and chosen binding. Keep the version, target and expected archive checksum in your application's dependency configuration. To follow announcements, choose **Watch → Custom → Releases** on GitHub.

Example using [GitHub CLI release download](https://cli.github.com/manual/gh_release_download) in PowerShell:

```powershell
$secureFileVersion = '0.1.0'
$secureFileTarget = 'x86_64-pc-windows-msvc'
$secureFileAsset = "securefile-$secureFileVersion-$secureFileTarget.zip"
New-Item -ItemType Directory -Force vendor/downloads | Out-Null
gh release download "v$secureFileVersion" --repo edincanada/SecureFile-Release --pattern $secureFileAsset --pattern "$secureFileAsset.sha256" --dir vendor/downloads
if ($LASTEXITCODE -ne 0) { throw 'SecureFile download failed' }
$expectedHash = ((Get-Content "vendor/downloads/$secureFileAsset.sha256" -Raw).Trim() -split '\s+')[0]
$actualHash = (Get-FileHash "vendor/downloads/$secureFileAsset" -Algorithm SHA256).Hash
if ($actualHash -ine $expectedHash) { throw 'SecureFile checksum mismatch' }
Expand-Archive -LiteralPath "vendor/downloads/$secureFileAsset" -DestinationPath vendor/securefile
```

On macOS/Linux with Bash (example ARM64 Mac):

```bash
version=0.1.0
target=aarch64-apple-darwin
asset="securefile-$version-$target.zip"
mkdir -p vendor/downloads vendor/securefile
gh release download "v$version" --repo edincanada/SecureFile-Release \
  --pattern "$asset" --pattern "$asset.sha256" --dir vendor/downloads
(cd vendor/downloads && shasum -a 256 -c "$asset.sha256") && \
  unzip "vendor/downloads/$asset" -d vendor/securefile
```

Use `android`, `ios` or `source` in place of the desktop triple for those bundles. Use a fresh extraction directory when upgrading. Assets exist only after the maintainer publishes a release; these commands illustrate the naming scheme, not an assertion that v0.1.0 is already published. A public asset also has a direct URL, for example:

```text
https://github.com/edincanada/SecureFile-Release/releases/download/v0.1.0/securefile-0.1.0-x86_64-pc-windows-msvc.zip
```

For public releases, an HTTPS downloader needs no token. GitHub CLI can use your normal authenticated session. For private releases, obtain your own fine-grained token with **Contents: Read-only** for this repository and set `GH_TOKEN` as described in [RELEASING.md](RELEASING.md); never distribute the maintainer's write token to consumers. GitHub documents [private release asset access](https://docs.github.com/en/rest/releases/assets#get-a-release-asset). Drafts require write access and are not the consumer distribution channel.

The adjacent checksum detects corruption; pin a previously reviewed hash in your application to detect later replacement. The maintainer can intentionally replace a mutable release under the same version: versioned download URLs stay the same, but hashes change. In that case review the replacement and update your pinned hash explicitly; existing downloads/caches do not update themselves. Public downloads are temporarily unavailable while replacement is in progress. The enclosed `release-manifest.json` records the original source commit and individual file hashes. Do not use GitHub's automatic “Source code” links for the library; those represent the release repository. Use the explicit `securefile-VERSION-source.zip` for Rust or rebuilding bindings.

## Choose a binding

The examples below assume the selected native archive is extracted into `vendor/securefile`. Keep headers/binding sources and native binaries on the same version. A process must match the native architecture (an x64 process needs an x64 library, even on an ARM64 OS).

| Application | Binding to include | Native payload |
|---|---|---|
| C or C++ desktop | `include/securefile.h`; C++ also `bindings/cpp/securefile.hpp` | Windows DLL + import library, or macOS dylib |
| C# desktop (.NET 8+) | `bindings/csharp/SecureFileLib.csproj` or `SecureFile.cs` | Matching DLL/dylib beside the application |
| Java desktop | `java/securefile.jar` | Matching DLL/dylib on `java.library.path` |
| Kotlin/JVM desktop | Java JAR, optionally `bindings/kotlin/SecureFile.kt` | Same JNI library as Java |
| Java/Kotlin Android | `android/securefile-android-release.aar`; optional Kotlin wrapper | AAR already includes all four native ABIs and Java bridge |
| C/C++ iOS | C header, optional C++ wrapper | Static `ios/SecureFile.xcframework` |
| C# iOS / Android | C# source plus platform host wiring below | XCFramework / Android AAR |
| Kotlin/Native | `bindings/kotlin-native/securefile.def` and `SecureFile.kt` | Static library for that exact Kotlin target |
| Rust | `source/` in the source archive | Built by Cargo for the consumer target |

All examples require an **absolute, trusted, application-private root directory that already exists**. Create parent directories before writes. Use a stable app-specific namespace such as `com.example.myapp.privatefiles`. Relative paths must remain identical when reading: moving or renaming an encrypted file to a different relative path requires decrypting and rewriting. Keep data on the same authorized OS identity/device; these are not portable encrypted exports.

### C++ and C

For Windows/MSVC, this minimal CMake configuration uses the shared library:

```cmake
cmake_minimum_required(VERSION 3.20)
project(MyApp LANGUAGES CXX)
set(SF "${CMAKE_CURRENT_SOURCE_DIR}/vendor/securefile")
add_library(securefile SHARED IMPORTED)
set_target_properties(securefile PROPERTIES
  IMPORTED_IMPLIB "${SF}/native/securefile.dll.lib"
  IMPORTED_LOCATION "${SF}/native/securefile.dll"
  INTERFACE_INCLUDE_DIRECTORIES "${SF}/include;${SF}/bindings/cpp")
add_executable(myapp main.cpp)
target_compile_features(myapp PRIVATE cxx_std_11)
target_link_libraries(myapp PRIVATE securefile)
add_custom_command(TARGET myapp POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy_if_different
  "$<TARGET_FILE:securefile>" "$<TARGET_FILE_DIR:myapp>")
```

```cpp
#include "securefile.hpp"
// applicationDataDirectory is an absolute private directory created by your host.
SecureFile files(applicationDataDirectory, "com.example.myapp.privatefiles");
files.writeAll("settings.enc", "hello");
std::string text = files.readAll("settings.enc");
files.writeBytes("bytes.enc", std::vector<uint8_t>{0, 1, 255});
auto bytes = files.readBytes("bytes.enc");
```

On macOS, set the imported location to `native/libsecurefile.dylib`, omit `IMPORTED_IMPLIB`, and embed/sign the dylib in your app with an appropriate install name/rpath. The host must be signed/provisioned for the Data Protection Keychain; a bare CLI can fail with an entitlement error. For iOS, add the static XCFramework to the Xcode target, link Security and CoreFoundation, and include the supplied headers. Do not embed the XCFramework as a dynamic framework.

For C, include only `securefile.h` and link the same native payload. Call `sf_abi_version()` (expect 1), then `sf_write`/`sf_read`. Check status codes and free returned output/error buffers using `sf_buffer_free`; follow the header's ownership contract. Static desktop linkage additionally needs Rust's platform native dependencies; the shared-library route above handles them in the native binary.

### C# desktop

Reference the supplied project and copy the native binary on build and publish. This Windows example is for an x64 application whose `.csproj` is at the application root:

```xml
<PropertyGroup>
  <TargetFramework>net8.0</TargetFramework>
  <PlatformTarget>x64</PlatformTarget>
</PropertyGroup>
<ItemGroup>
  <ProjectReference Include="vendor/securefile/bindings/csharp/SecureFileLib.csproj" />
  <!-- Exclude vendor sources from the app SDK's automatic compilation. -->
  <Compile Remove="vendor/**/*.cs" />
  <Content Include="vendor/securefile/native/securefile.dll" Link="securefile.dll"
        CopyToOutputDirectory="PreserveNewest" CopyToPublishDirectory="PreserveNewest" />
</ItemGroup>
```

On macOS, use the matching archive, `libsecurefile.dylib` in the copy item and an appropriate process architecture; signing and Keychain access are still required. An alternative to the project reference is linking **only** `bindings/csharp/SecureFile.cs` into your project; do not include both.

```csharp
using SecureFileLib;
using System;
using System.IO;

string root = Path.Combine(
    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
    "ExampleApp", "PrivateFiles");
Directory.CreateDirectory(root);
var files = new SecureFile(root, "com.example.myapp.privatefiles");
files.WriteAll("settings.enc", "hello");
string text = files.ReadAll("settings.enc");
files.WriteBytes("bytes.enc", new byte[] { 0, 1, 255 });
byte[] bytes = files.ReadBytes("bytes.enc");
```

The wrapper uses P/Invoke and checks ABI version 1. Catch `SecureFileException` and inspect `Code`; OS key access failures must be handled by the application. No NuGet restore source is needed for this source/project integration.

### Java and Kotlin/JVM desktop

Add the JAR to your application. Gradle Kotlin DSL, assuming `vendor/` is beneath the Gradle project:

```kotlin
dependencies {
    implementation(files("vendor/securefile/java/securefile.jar"))
}
tasks.withType<JavaExec>().configureEach {
    jvmArgs("-Djava.library.path=${project.file("vendor/securefile/native").absolutePath}")
}
```

Configure the same native search path in your packaged app's JVM launcher. Do not add the Android bridge or AAR to a desktop app. The JAR targets Java 8 bytecode; the native library includes the required JNI exports.

```java
java.nio.file.Path root = java.nio.file.Paths.get(applicationDataDirectory);
java.nio.file.Files.createDirectories(root);
io.securefile.SecureFile files = new io.securefile.SecureFile(
    root.toAbsolutePath().toString(), "com.example.myapp.privatefiles");
files.writeAll("settings.enc", "hello");
String text = files.readAll("settings.enc");
files.writeBytes("bytes.enc", new byte[] { 0, 1, (byte)255 });
byte[] bytes = files.readBytes("bytes.enc");
```

Kotlin can call that Java class directly. For the Kotlin wrapper, copy `bindings/kotlin/SecureFile.kt` into your app's Kotlin source directory:

```kotlin
val files = io.securefile.kotlin.SecureFile(rootPath, "com.example.myapp.privatefiles")
files.writeAll("settings.enc", "hello")
val text = files.readAll("settings.enc")
val bytes = files.readBytes("bytes.enc") // after writing that file
```

### Android Java/Kotlin

Extract the Android bundle into `vendor/securefile` and use its AAR in the Android application module (adjust the relative path if `vendor` is at the Gradle root):

```kotlin
dependencies {
    implementation(files(rootProject.file("vendor/securefile/android/securefile-android-release.aar")))
}
```

Do not also add the desktop JAR, separately compile the Java binding sources, or package `native/` yourself; the AAR includes Java classes, native libraries and shrinker rules. Minimum Android API is 23. Initialize the bridge in each process before any SecureFile call, ideally in your registered `Application.onCreate`:

```java
@Override public void onCreate() {
    super.onCreate();
    io.securefile.AndroidKeyStoreBridge.initialize(getApplicationContext());
}
```

```kotlin
val root = applicationContext.noBackupFilesDir
val files = io.securefile.SecureFile(root.absolutePath, "com.example.myapp.privatefiles")
files.writeAll("settings.enc", "hello")
val text = files.readAll("settings.enc")
files.writeBytes("bytes.enc", byteArrayOf(0, 1, -1))
val bytes = files.readBytes("bytes.enc")
```

You may also copy the Kotlin wrapper into the app and use `io.securefile.kotlin.SecureFile`. Keep keystore-bound ciphertext out of ordinary backups, and use the same normal storage context in every process. Native Android C/C++ consumers can use `native/<abi>/libsecurefile.so` and the headers, but must also package and initialize the Java bridge from the AAR before native access.

### C# mobile / MAUI

Mobile integration requires host-project configuration; the release is not a finished MAUI/NuGet package. Compile `bindings/csharp/SecureFile.cs` into your mobile app using a linked `Compile` item instead of referencing the desktop project. For a bundle extracted into `vendor/securefile`:

```xml
<ItemGroup>
  <Compile Remove="vendor/**/*.cs" />
  <Compile Include="vendor/securefile/bindings/csharp/SecureFile.cs" Link="Bindings/SecureFile.cs" />
</ItemGroup>
```

Use one copy of this C# source across your mobile targets. Adjust the path if using separate bundle directories.

On iOS, place the iOS bundle in `vendor/securefile-ios`, then configure the iOS target:

```xml
<ItemGroup Condition="$([MSBuild]::GetTargetPlatformIdentifier('$(TargetFramework)')) == 'ios'">
  <NativeReference Include="vendor/securefile-ios/ios/SecureFile.xcframework">
    <Kind>Static</Kind>
    <ForceLoad>True</ForceLoad>
    <Frameworks>Security CoreFoundation</Frameworks>
  </NativeReference>
</ItemGroup>
```

The C# source selects `__Internal` under `IOS`/`__IOS__`. Your signed app must have the correct Keychain entitlements and authorized access group. Select the XCFramework slice matching device or simulator architecture.

On Android, create a .NET Android Java binding library targeting `net8.0-android` (or your app's compatible version), include the AAR as an `AndroidLibrary` item, and reference that project from your app:

```xml
<ItemGroup>
  <AndroidLibrary Include="Jars/securefile-android-release.aar" />
</ItemGroup>
```

Inspect the generated binding's namespace and call its `AndroidKeyStoreBridge.Initialize(Application.Context)` before any C# SecureFile call. Do not separately package native `.so` files if the AAR binding already includes them. Use the app's no-backup directory for the root. Both mobile configurations need compilation and device/runtime validation in your particular host; no generated .NET Android binding project is included in the archive.

### Kotlin/Native

Use the matching iOS/macOS archive. Copy `bindings/kotlin-native/SecureFile.kt` into the appropriate native source set. Configure cinterop per target, for example inside the `iosArm64` target configuration:

```kotlin
compilations.getByName("main").cinterops.create("securefile") {
    definitionFile.set(project.file("vendor/securefile/bindings/kotlin-native/securefile.def"))
    includeDirs(project.file("vendor/securefile/include"))
}
binaries.all {
    linkerOpts("-L${project.file("vendor/securefile/native/aarch64-apple-ios").absolutePath}")
}
```

For `iosSimulatorArm64`, change the native directory to `native/aarch64-apple-ios-sim`; for `iosX64`, use `native/x86_64-apple-ios`. macOS archives have their static library directly in `native/`. The `.def` adds the platform framework libraries. Resolve any additional Rust static linker dependencies reported by `cargo rustc --release --target TARGET -- --print native-static-libs` when rebuilding the source.

```kotlin
val files = io.securefile.native.SecureFile(rootPath, "com.example.myapp.privatefiles")
files.writeAll("settings.enc", "hello")
val text = files.readAll("settings.enc")
```

Windows Kotlin/Native uses MinGW, which does not match the MSVC release bundle. Download the source archive and build `cargo build --release --locked --target x86_64-pc-windows-gnu` with a matching GNU toolchain, then use the generated static library directory for cinterop. Kotlin/Native is delivered as source/configuration, not a compiled KLIB.

### Rust

Download `securefile-VERSION-source.zip` and extract it into `vendor/securefile-source`. Add this path dependency to your application's Cargo.toml:

```toml
[dependencies]
securefile = { path = "vendor/securefile-source/source", version = "=0.1.0" }
```

```rust
use securefile::SecureFile;
let root = std::path::Path::new(application_data_directory);
std::fs::create_dir_all(root)?;
let files = SecureFile::new(root, "com.example.myapp.privatefiles")?;
files.write_text("settings.enc", "hello")?;
let text = files.read_text("settings.enc")?;
files.write_all("bytes.enc", &[0, 1, 255])?;
let bytes = files.read_all("bytes.enc")?;
```

Cargo builds for your target and still needs the appropriate SDK/toolchain. Commit your application's Cargo.lock: Cargo uses the root application's dependency resolution, not a path dependency's lockfile. Do not point Cargo's `git` option at the release repository, which hosts release assets rather than this Rust crate. Linux has no production encryption backend.
