<!-- Copyright 2026 Ed Arvelaez. Licensed under the Apache License, Version 2.0; see LICENSE. -->

# Creating a release

`scripts/release.py` creates versioned archives locally, then uploads them to a **draft** GitHub release in [edincanada/SecureFile-Release](https://github.com/edincanada/SecureFile-Release). Its destination is fixed in the script; your source repository's remotes are untouched. Local preparation does not need a token; uploads use the token described below. Run commands from this checkout, or invoke the script by absolute path. Python 3.10+ is required; use `python3` instead of `python` on macOS/Linux.

## One-time token and repository setup

Install [GitHub CLI](https://cli.github.com/) (`winget install --id GitHub.cli --exact` on Windows) and Git. Restart your terminal after installation.

Your fine-grained token should have:

- Resource owner: `edincanada`.
- Repository access: **Only select repositories**, with **SecureFile-Release** selected.
- Repository permissions: **Contents: Read and write**. Metadata read access is supplied by GitHub. No Actions, Workflows or Packages permission is needed for this script.
- A suitable expiration date; renew it when necessary. If the repository belongs to an organization, complete any required approval.

GitHub documents the required [release API permission](https://docs.github.com/en/rest/releases/releases#create-a-release) and [fine-grained token setup](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens).

Ensure the release repository has an initial commit on its default branch (creating its README in GitHub is sufficient). Release tags refer to that repository's commits; the actual library source commit is recorded separately in release notes and every archive's manifest. If a matching tag already exists in the release repository, GitHub uses it; reserve these version tags for this process.

Pass the token through `GH_TOKEN`, which [GitHub CLI reads directly](https://cli.github.com/manual/gh_help_environment). Do not put it in a script, URL, command argument, tracked `.env`, or VS Code task. In Windows PowerShell 5.1 or PowerShell 7, prompt without placing the token in command history:

```powershell
$releaseCredential = Get-Credential -UserName 'edincanada' -Message 'Paste the release PAT in the password field'
$env:GH_TOKEN = $releaseCredential.GetNetworkCredential().Password
Remove-Variable releaseCredential
# Check access without printing the token:
gh api repos/edincanada/SecureFile-Release --jq .full_name
```

On macOS/Linux with Bash:

```bash
read -r -s -p 'Release PAT: ' GH_TOKEN
printf '\n'
export GH_TOKEN
gh api repos/edincanada/SecureFile-Release --jq .full_name
```

No `gh auth login` is needed when using `GH_TOKEN`. The variable applies only to this shell and its children. The release script removes `GH_TOKEN` and `GITHUB_TOKEN` from native build subprocesses. Remove the token when finished (`Remove-Item Env:GH_TOKEN` in PowerShell; `unset GH_TOKEN` in Bash). CI can supply the same variable from a repository/environment secret; the source repository's automatic `GITHUB_TOKEN` does not grant access to a different repository.

A 404 can mean the repo is private and the token cannot see it. Check repository selection, expiration, owner and approvals. A 403 can indicate inadequate permissions or repository policy. The script never prints the token, but avoid shell debug tracing while supplying credentials.

## Run through GitHub Actions

The source `SecureFile` repository's Actions secret **`SECUREFILE_RELEASE_TOKEN`** supplies the fine-grained token to [`.github/workflows/release.yml`](.github/workflows/release.yml). The workflow maps it to `GH_TOKEN` only on the upload step. Build jobs receive no release token; the workflow's built-in token has only source `contents: read` permission.

1. Generate, review and commit `Cargo.lock` as described below, together with the release scripts, workflow, documentation and desired `Cargo.toml` version. Push those commits. The workflow must be present on the repository's default branch to appear as a manually runnable workflow in GitHub.
2. In **SecureFile → Actions → Create release draft → Run workflow**, select the branch/revision to release and start the run. Every job checks out the same source commit. No release is started automatically on a push or pull request.
3. The validation job runs the Python tests and creates the source archive. If Cargo.lock is missing, it fails before native jobs start. Native jobs prepare Windows x64/MSVC, macOS ARM64, macOS Intel, Android (four ABIs/AAR), and iOS (device/simulator XCFramework) archives. Java desktop JARs and binding sources are included by the existing release script.
4. After **all** platform jobs succeed, a single upload job downloads their archives/checksums and calls `scripts/release.py upload`. It creates or resumes the matching draft in `SecureFile-Release`. The run summary links to the destination releases page.
5. Review and publish the draft there using the final steps below. The workflow does not automatically publish it.

The workflow installs JDK 17, Gradle 8.9, Android SDK 35/build tools 35.0.0 and NDK 27.3.13750724 where needed, and prepares mobile Rust targets through `scripts/dev.py`. It runs desktop Rust tests during packaging; mobile runtime tests and signed Apple Keychain tests still need their own validation. Runs are serialized so two workflow runs cannot assemble drafts concurrently. GitHub documents the [runner labels](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) used for the two macOS architectures.

For a failed upload, use **Re-run failed jobs** to reuse archives from successful build jobs. Rebuilding every archive can change ZIP timestamps/hashes even for the same commit; the upload script refuses to replace differing remote assets. Do not run a second release of an already published version. Artifacts are retained for 14 days; after they expire, prepare a new release version as needed.

## Prepare the source revision

1. Update `[package].version` in `Cargo.toml`. Use a new version for changed binaries; `0.2.0-rc.1` becomes a prerelease automatically.
2. Install Rust/toolchains and SDKs described in [README.md](README.md). Run `cargo generate-lockfile` if there is no lockfile. Review and **commit Cargo.lock**, the version change, these scripts, documentation and all source changes. Use the identical source commit on every build host.
3. Run the appropriate validation in [VALIDATION.md](VALIDATION.md), including mobile device and signed Apple host checks as applicable. Desktop preparation runs `cargo test --locked --all-features --all-targets`; mobile preparation builds but does not run device tests. A build alone is not a security audit or a platform runtime check.

Preparation requires a clean working tree and builds an isolated `git archive HEAD` snapshot. Untracked changes are rejected; ignored local files are excluded. Only committed source is packaged. Each native build uses the committed lockfile with `--locked`; a missing or outdated lockfile fails. The lockfile pins Rust dependencies, not SDKs/toolchains or every Gradle transitive dependency.

## Build archives

```powershell
# On Windows, in Developer PowerShell with an MSVC Rust toolchain and JDK 17+:
python scripts/release.py prepare --platform windows
# Include a source archive once per version (also usable for Rust consumers):
python scripts/release.py prepare --platform source
```

```bash
# On a Mac with Xcode Command Line Tools, Rust and JDK 17+:
python3 scripts/release.py prepare --platform macos
# On a Mac with full Xcode and the iOS SDK:
python3 scripts/dev.py setup --platform ios
python3 scripts/release.py prepare --platform ios
# On a host with JDK 17, Gradle 8.9, Android SDK 35 and a matching NDK:
python3 scripts/dev.py setup --platform android
python3 scripts/release.py prepare --platform android
```

`--platform host` (the default) selects Windows/macOS. Linux cannot produce a production desktop bundle because the library has no Linux key provider. Windows bundles require MSVC; Windows Kotlin/Native consumers need a separate source build with MinGW. Desktop archives contain one architecture, matching `rustc -vV`'s host triple. To release macOS Intel and ARM64, prepare on each matching Rust host toolchain and upload both distinct triples.

Output defaults to `dist/releases/`; choose another directory with `--output PATH`. Existing output files are never replaced. Build outputs are isolated in temporary directories and removed after preparation. Every ZIP has a neighboring `.zip.sha256` file. A ZIP's root contains `release-manifest.json` with version, source commit, lockfile hash, target and SHA-256 hashes for the enclosed files.

| Example asset (version 0.1.0) | Contents |
|---|---|
| `securefile-0.1.0-x86_64-pc-windows-msvc.zip` | DLL, import/static libraries in `native/`; Java 8-compatible `java/securefile.jar`; headers, binding sources, docs, license, lockfile |
| `securefile-0.1.0-aarch64-apple-darwin.zip` | ARM64 dylib/static library, Java JAR, same headers/binding sources/docs |
| `securefile-0.1.0-x86_64-apple-darwin.zip` | Intel macOS equivalent |
| `securefile-0.1.0-android.zip` | `android/securefile-android-release.aar`, four ABI shared libraries in `native/<abi>/`, binding sources/docs |
| `securefile-0.1.0-ios.zip` | `ios/SecureFile.xcframework` and static libraries in `native/<rust-target>/` for device ARM64, simulator ARM64 and simulator x64; headers/binding sources/docs |
| `securefile-0.1.0-source.zip` | Committed source under `source/`, including Cargo.lock |

Binding sources are included for consumers to select. C# is supplied as source/project, Kotlin/JVM as source plus the Java JAR/AAR, Kotlin/Native as source/cinterop configuration. This script does not publish NuGet, Maven, KLIB or crates.io packages. The source archive is the original library source; GitHub's automatic “Source code” downloads correspond to the separate release repository instead.

## Upload and publish

Set `GH_TOKEN` as above on the upload host. Copy archives **and their checksum files** from other build hosts to this machine if desired. Upload an explicit list of ZIP files:

```powershell
python scripts/release.py upload dist/releases/securefile-0.1.0-x86_64-pc-windows-msvc.zip dist/releases/securefile-0.1.0-source.zip
# Optional UTF-8 Markdown notes on the first upload:
# python scripts/release.py upload PATH-TO-ZIP --notes PATH-TO-NOTES.md
```

The script creates a draft `v0.1.0`, or resumes the matching draft. Invoke it again with the macOS, Android and iOS archives to add platforms before publication. Bundles must share the exact version, source commit and lockfile hash. Upload commands also work from a source checkout with local edits because only the supplied, verified bundles are uploaded.

Retries compare existing remote assets byte for byte and skip identical files. A differing asset or a published release causes failure; the script never overwrites/deletes a remote asset. Following a partial upload, rerun the same command. If a failed GitHub upload leaves a zero-byte/starter asset, remove that failed asset in the draft's GitHub UI and retry. An existing draft without the script's source marker is rejected. Coordinate uploads to avoid concurrent creation of the same draft.

Open [the release repository's releases](https://github.com/edincanada/SecureFile-Release/releases), edit the draft, review the platform set, notes and checksums, then click **Publish release**. Alternatively, after review:

```powershell
gh release edit v0.1.0 --repo edincanada/SecureFile-Release --draft=false
```

Keep release assets stable after publication. Use a new version for corrections. Consumers can follow [CONSUMING.md](CONSUMING.md) to pin a version and wire their selected binding into their app.
