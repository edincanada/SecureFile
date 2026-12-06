<!-- Copyright 2026 Ed Arvelaez. Licensed under the Apache License, Version 2.0; see LICENSE. -->

# Creating a release

`scripts/release.py` creates versioned archives locally, then uploads them to a GitHub release (a **draft** by default; `--publish` publishes after all uploads succeed) in [edincanada/SecureFile-Release](https://github.com/edincanada/SecureFile-Release). Its destination is fixed in the script; your source repository's remotes are untouched. Local preparation does not need a token; uploads use the token described below. Run commands from this checkout, or invoke the script by absolute path. Python 3.10+ is required; use `python3` instead of `python` on macOS/Linux.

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

## Release by pushing a tag

The source `SecureFile` repository's Actions secret **`SECUREFILE_RELEASE_TOKEN`** supplies the fine-grained token to [`.github/workflows/release.yml`](.github/workflows/release.yml). The workflow maps it to `GH_TOKEN` only on the upload/publish step. Build jobs receive no release token; the workflow's built-in token has only source `contents: read` permission.

Push a source tag named **`release-VERSION`**, for example `release-0.1.0`. The version must exactly match `[package].version` in Cargo.toml at that tagged commit. A mismatched or malformed tag fails before native builds. The destination repository keeps the consumer-facing tag **`vVERSION`**: source `release-0.1.0` publishes destination release `v0.1.0`, so existing consumer download URLs stay the same. A version such as `0.2.0-rc.1` becomes a GitHub prerelease.

After committing the desired code, workflow and lockfile (see the next section):

```powershell
# Start with develop containing the committed release changes.
git switch develop
git push origin develop
# Cargo.toml must contain version = "0.1.0" for this tag.
git tag -a release-0.1.0 -m "Release SecureFile 0.1.0"
git push origin release-0.1.0
```

You do not need to set a local GH_TOKEN to push the source tag; Git uses your ordinary source-repository credentials. GitHub Actions reads SECUREFILE_RELEASE_TOKEN for the destination upload. The workflow must be included in the tagged commit. GitHub documents [tag push filters](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onpushbranchestagsbranches-ignoretags-ignore).

Every job checks out the tagged source commit. The validation job checks the tag, runs the Python tests and creates the source archive; a missing Cargo.lock fails before native jobs start. The release workflow then calls the same `ci.yml` used for develop through `workflow_call`: Linux/macOS/Windows Python tests, Rust tests/coverage and desktop builds, plus Android native and iOS XCFramework builds. All those jobs must pass before release packaging starts. The release path is a superset of develop CI because it reuses the entire CI definition and adds packaging/publication. No release secret is passed to the reusable CI. Release packaging jobs prepare Windows x64/MSVC, macOS ARM64, macOS Intel, Android (four ABIs/AAR), and iOS (device/simulator XCFramework) archives. Java desktop JARs and binding sources are included by the shared release script.

After **full CI and all release packaging jobs** succeed, one upload job downloads the archives/checksums and calls `scripts/release.py upload --publish --replace`. The script creates a new release or replaces an existing mutable release of that version in SecureFile-Release. It verifies all supplied bundles before mutation, moves an existing release to draft, replaces its assets/checksums and source metadata, then publishes it. An upload failure leaves the draft unpublished. No release runs for ordinary branch pushes or pull requests.

For a manual draft, open **SecureFile → Actions → Release library → Run workflow**, select a branch/revision and start the run. The workflow must exist on the repository's default branch to appear as manually runnable. Manual runs upload a draft for review and publication using the final steps below, even when the selected revision is a tag. Check **Replace existing release** to replace an existing version with a draft; the option defaults to false.

The workflow installs JDK 17, Gradle 8.9, Android SDK 35/build tools 35.0.0 and NDK 27.3.13750724 where needed, and prepares mobile Rust targets through `scripts/dev.py`. It runs desktop Rust tests during packaging; mobile runtime tests and signed Apple Keychain tests still need their own validation. Runs are serialized so two workflow runs cannot assemble releases concurrently. GitHub documents the [runner labels](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) used for the two macOS architectures.

For a failed upload, use **Re-run failed jobs** to reuse archives from successful build jobs. Tag runs use replacement mode, so they can resume a partially replaced draft. Artifacts are retained for 14 days. A re-run builds the commit from the original workflow run; moving the tag and pushing it creates a new run for the newly tagged commit.

## Replace a previously published version

After committing/pushing the desired code and these workflow changes, move the source release tag to that commit and push that specific tag with force:

```powershell
git switch develop
git push origin develop
# Cargo.toml must still contain version = "0.1.0".
git tag -f -a release-0.1.0 -m "Rebuild SecureFile 0.1.0"
git push --force origin refs/tags/release-0.1.0
```

This triggers full CI, release packaging, then replacement/publication of destination `v0.1.0`. The source repository's tag rules must allow updating that tag. Updating the tag locally alone does not start a workflow. The commit selected by the tag must contain the replacement-capable workflow and scripts.

Replacement keeps the destination release/tag name and asset filenames. The release is temporarily a draft, so public downloads are unavailable while assets are replaced. Asset replacement uses GitHub CLI's `--clobber`, which deletes each old asset before uploading its replacement. If upload fails, the previous public set is not automatically restored; retry the replacement to finish, then publish. Release notes are regenerated with the new source commit/lockfile marker; supply `--notes` for additional custom notes when running the script locally.

The script requires new bundles covering **every existing asset** before changing the release. Supply all platform ZIPs and their adjacent checksums together. This prevents leaving old platform assets under new source metadata. It checks GitHub's immutable flag before any mutation: [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) cannot be replaced, even with this option. Use a new version for an immutable release.

Consumers keep the same versioned URLs, but ZIP hashes change. Consumers who pin a previous SHA-256 must update that pin; previously cached/downloaded binaries do not update themselves. Prefer new version numbers when consumers need stable historical artifacts, and use replacement when intentionally rebuilding the same version.

For local replacement, after preparing/copying the complete bundle set, run `python scripts/release.py upload --replace --publish ZIP1 ZIP2 ...`. Omit `--publish` to leave the replacement as a draft. Local uploads without `--replace` retain the original no-overwrite behavior.

## What generating and committing Cargo.lock means

`Cargo.toml` declares which dependency versions are allowed. `Cargo.lock` is generated by Cargo and records the exact versions and package checksums selected, including dependencies of dependencies. Committing it records that selection with the source. All release hosts use it with `--locked`, which fails rather than silently changing the selection. See the [Cargo lockfile guide](https://doc.rust-lang.org/cargo/guide/cargo-toml-vs-cargo-lock.html).

The initial `Cargo.lock` for 0.1.0 has been generated and validated with `cargo metadata --locked`. You can skip generation while that file is present; it still needs to be committed with the release changes.

For a checkout without a lockfile, install Rust/Cargo through [rustup](https://rustup.rs/) if `cargo --version` is unavailable, then open a new terminal and run:

```powershell
cargo generate-lockfile
code Cargo.lock
```

Cargo writes the file; you do not create its contents by hand. Review means inspect the selected dependency names/versions and any changes from the previous lockfile. Before a production release, run the tests and dependency audit described in VALIDATION.md; a lockfile alone is not a security review.

For the initial release, commit the generated lockfile and the tag-release workflow changes, then push:

```powershell
git add Cargo.lock .github/workflows/release.yml scripts/release.py scripts/tests/test_release.py README.md RELEASING.md VALIDATION.md
git commit -m "Enable tag-triggered releases and lock Rust dependencies"
git push origin develop
```

You only need this initial lockfile creation once. Keep Cargo.lock committed and update it intentionally when dependency or package-version changes require it; you do not need to regenerate it for an unchanged dependency selection on every release. If you tag before these changes are committed, that tag refers to the older code and will not include them.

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

By default the script creates a draft `v0.1.0`, or resumes the matching draft. Add `--publish` only when all desired platform ZIPs are supplied together to publish automatically after their uploads finish. Invoke it again with the macOS, Android and iOS archives to add platforms before publication. Bundles must share the exact version, source commit and lockfile hash. Upload commands also work from a source checkout with local edits because only the supplied, verified bundles are uploaded.

Release snapshots explicitly disable Git's automatic CRLF conversion and use LF endings so Windows, macOS and Linux produce the same lockfile hash. Builds that change the snapshot's lockfile are rejected. If upload reports mismatched metadata, its error lists the version, source commit and lockfile hash for each archive. Rebuild the complete bundle set from one committed revision with the corrected scripts; retrying upload with old mismatched archives will still fail.

Without `--replace`, retries compare existing remote assets byte for byte and skip identical files; a differing asset, published release or mismatched source marker causes failure. With `--replace`, an existing mutable release is moved to draft and all supplied ZIP/checksum assets are overwritten; every previous asset must be covered by the supplied bundle set. After a partial upload, rerun the same command. Coordinate local uploads to avoid concurrent mutation of the same release; workflow runs are already serialized.

Open [the release repository's releases](https://github.com/edincanada/SecureFile-Release/releases), edit the draft, review the platform set, notes and checksums, then click **Publish release**. Alternatively, after review:

```powershell
gh release edit v0.1.0 --repo edincanada/SecureFile-Release --draft=false
```

Publishing a draft makes its current asset set public. Same-version replacements follow the process above. Consumers can follow [CONSUMING.md](CONSUMING.md) to pin a version and wire their selected binding into their app.
