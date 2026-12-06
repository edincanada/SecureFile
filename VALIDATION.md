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


## Tag-triggered publication (Windows checkout, 2026-12-06)

- The release workflow now accepts source `release-*` tag pushes, validates the tag against Cargo.toml, builds all platforms from that tagged commit, then publishes destination `vVERSION` after all ZIP/checksum uploads succeed. Manual dispatch still creates a draft. The workflow is now named **Release library**.
- All 30 Python tests pass, including matching/mismatched stable and prerelease tags, publication ordering, keeping a draft unpublished after an upload failure, and reporting publication failures. Workflow YAML, trigger/dependency/secret configuration, script arguments and Bash syntax are checked locally. Native builds, live GitHub events/uploads/publication and token access remain unverified.
- Cargo/rustc remain unavailable locally, so Cargo.lock has not been generated. RELEASING.md explains its purpose and gives the exact initial generation/commit/push and subsequent release-tag commands.


## Dependency lockfile generation (Windows checkout, 2026-12-06)

- Generated Cargo.lock with Cargo from a temporary, isolated Rust 1.100.1 toolchain. CARGO_HOME and RUSTUP_HOME were scoped to a temporary directory; the user's persistent PATH and normal Rust installation were not changed. Earlier notes about the absent lockfile/toolchain describe the state before this step.
- `cargo metadata --locked --format-version 1` successfully resolved the committed-manifest dependency selection: 64 packages including securefile (63 dependency packages). All dependencies that declare a Rust minimum declare a version no greater than the crate's Rust 1.85 minimum. This is a manifest/MSRV check, not an actual build with Rust 1.85 or a vulnerability audit.
- Cargo.lock is present but not committed. No native build/test or release publication was performed as part of lockfile generation.

## Workflow trigger filtering (Windows checkout, 2026-12-06)

- Restricted the CI workflow's automatic trigger to pushes to `develop` and removed its pull-request trigger, so updates to feature branches do not start the full CI matrix. Release-tag pushes still trigger only the separate `release-*` release workflow. Both workflows retain manual dispatch.
- Parsed both workflow YAML files and checked the branch/tag/event filters locally. No remote workflow run was triggered as part of this change.


## Release path includes full develop CI (Windows checkout, 2026-12-06)

- Enabled `workflow_call` on ci.yml and added a reusable CI job in release.yml after source/tag validation. Release packaging and upload/publication explicitly depend on successful full CI. Develop and releases therefore use the same Linux/macOS/Windows tests, coverage and builds plus Android/iOS builds. Release packaging/publication adds to that shared baseline. Manual draft runs follow the same full-CI gate.
- Pinned CI checkouts to the triggering commit and disabled persisted checkout credentials. No release secret is passed to the reusable CI. Existing develop-only push filters, release-tag filters and manual triggers are preserved.
- Locally parsed both workflow YAML files and checked the shared workflow reference, original CI job coverage, triggering commit, permissions, secret isolation and dependency gates. No hosted CI build or release was run here.


## Same-version release replacement (Windows checkout, 2026-12-06)

- Added `upload --replace`: validate every local bundle before remote mutation; require bundles covering every existing asset; reject immutable releases; move mutable releases to draft; regenerate source notes; overwrite ZIP/checksum assets with `--clobber`; publish only after every upload succeeds. Default local uploads still refuse overwrites. Tag runs now use replacement mode after full CI and packaging; manual runs offer an explicit replacement checkbox and leave a draft.
- All 37 Python tests pass. New tests cover replacing published releases and drafts from different source metadata, replacement ordering and notes, initial release creation with replacement enabled, incomplete/immutable replacement rejection, corrupt bundles failing before network access, redraft/upload failures preventing publication, and manual replacement remaining a draft. Workflow YAML, shared-CI dependencies, replacement flags, input defaults, token scope and Bash syntax were checked locally.
- No live GitHub release was changed, no source tag was moved/pushed, and GitHub API replacement behavior has not been exercised against a real repository here. Replacement is not atomic: public downloads are unavailable while the release is a draft, and an upload failure does not restore overwritten assets. RELEASING.md and CONSUMING.md describe retry and checksum implications.
