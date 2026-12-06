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

# Delivery validation

Actual checks performed in Linux environment:

- C++ wrapper compiled using g++ (C++11 and C++17, warnings as errors); mock-C-ABI roundtrip, embedded NUL, binary, empty data, error and memory ownership smoke test passed. This does not exercise Rust, encryption or OS keystores.
- Java desktop binding compiled with javac (warnings as errors after adding exception serialVersionUID).
- Kotlin/JVM wrapper compiled against the Java binding with kotlinc.
- iOS build shell script syntax checked with bash -n.

Not verified: Cargo build/test (cargo and rustc unavailable; network DNS unavailable for toolchain installation), any real keystore or Rust JNI/FFI integration, Apple/Windows C shims, Android bridge/AAR/instrumentation (no SDK/NDK), Kotlin/Native cinterop (no native compiler), C#/.NET (no dotnet), XCFramework, GitHub Actions execution, dependency audit or target ABI linkage. No prebuilt binaries, generated Cargo.lock, published packages or Gradle wrapper included. Native code and packaging require build/test iteration on each target. Do not treat this prototype as production-ready or security-reviewed.

Suggested release gates: resolve and lock dependencies; cargo fmt/check/test/build and cargo audit; native C ABI and JNI roundtrips on all supported OS/architectures; signed Apple hosts and real iOS hardware; Android emulator plus real-device test and multiprocess alias creation; C#/Kotlin Native compile and integration; concurrent process tests, key loss/locked device tests, adversarial ciphertext fuzzing, crash and storage-failure tests; independent security review and documented migration/recovery policy.

## Shared developer tooling (Windows checkout, 2026-12-05)

- Added Python build, setup, host test, Android device test and host coverage commands in `scripts/dev.py`; VS Code tasks and GitHub Actions call these commands. iOS packaging continues through `scripts/build-ios.sh`.
- The developer-script tests pass using Python 3.14 on Windows. They check command orchestration with mocked native tools, coverage reports/CI summary handling, incompatible hosts, missing prerequisites and failure propagation. The subprocess wrapper is also exercised with real Python child processes from another working directory.
- These checks do not build Rust or validate encryption, platform SDKs, packaging or device execution. Cargo/rustc are unavailable in this checkout's execution environment; the updated GitHub workflow has not been run here.

## Release tooling (Windows checkout, 2026-12-06)

- Added `scripts/release.py`, release-maintainer instructions in `RELEASING.md`, and pinned-release/binding integration examples in `CONSUMING.md`. Native builds use the existing developer tooling with a new `--locked` option. Desktop preparation also runs locked host Rust tests and compiles the Java JAR; Android preparation verifies all four ABI libraries in the AAR.
- All 26 Python developer/release tests pass. Release checks exercise real Git snapshot/source-archive preparation in temporary repositories, rejection of uncommitted files and missing lockfiles, ZIP/file-manifest checksums and corruption, mixed-source rejection, locked build arguments, build-failure handling, credential removal from build environments, draft-only upload orchestration and retry behavior. GitHub operations and native build commands are mocked.
- Native release builds, JAR/AAR/XCFramework production, real token permissions, GitHub uploads/publication and consumer application/device integration have not been verified here. Cargo/rustc, JDK tools and GitHub CLI are unavailable in this environment. No release was uploaded or published, and no Cargo.lock was generated. Generate/review/commit the lockfile and source changes on a host with Rust before preparing the first release.


## Release Actions workflow (Windows checkout, 2026-12-06)

- Added `.github/workflows/release.yml` (**Create release draft**) with manual dispatch, source validation, Windows x64/macOS ARM64/macOS Intel/Android/iOS packaging through the shared scripts, artifact collection and one draft upload step using `SECUREFILE_RELEASE_TOKEN` as `GH_TOKEN`. All jobs use the dispatched commit; uploads wait for every build to succeed. The release token is scoped to the upload step.
- Locally checked workflow YAML, job dependencies, platform coverage, script arguments, shell syntax and secret placement. The existing 26 Python tests pass. The workflow has not been pushed or run here; neither the repository secret nor real native builds/uploads have been verified. Cargo.lock is still absent from this checkout and must be generated, reviewed and committed before the first release run.
