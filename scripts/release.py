#!/usr/bin/env python3
# Copyright 2026 Ed Arvelaez
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Build versioned bundles and manage releases in edincanada/SecureFile-Release."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import dev

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "edincanada/SecureFile-Release"


def command(*args, cwd=None, capture=False, env=None):
    result = subprocess.run([str(arg) for arg in args], cwd=cwd or ROOT, env=env,
                            check=True, text=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def package_version(root):
    package = (root / "Cargo.toml").read_text(encoding="utf-8").split("[package]", 1)[1].split("[", 1)[0]
    match = re.search(r'^version\s*=\s*"([^"]+)"', package, re.MULTILINE)
    if not match or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", match[1]):
        raise RuntimeError("Cargo.toml must contain a release version such as 0.1.0 or 0.2.0-rc.1.")
    return match[1]


def check_tag(args):
    version = package_version(ROOT)
    expected = "release-" + version
    if args.tag != expected:
        raise RuntimeError(f"Source tag must be {expected} to match Cargo.toml; received {args.tag!r}.")
    print(f"Source tag {args.tag} matches Cargo.toml; destination release will be v{version}.")


def copy_file(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def archive_bundle(stage, output, name, metadata):
    files = {str(path.relative_to(stage).as_posix()): digest(path)
             for path in sorted(stage.rglob("*")) if path.is_file()}
    (stage / "release-manifest.json").write_text(
        json.dumps(dict(metadata, files=files), indent=2) + "\n", encoding="utf-8")
    archive = output / f"{name}.zip"
    checksum = output / f"{name}.zip.sha256"
    if archive.exists() or checksum.exists():
        raise RuntimeError(f"Output already exists: {archive}. Use another --output directory.")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(stage).as_posix())
    checksum.write_text(f"{digest(archive)}  {archive.name}\n", encoding="ascii")
    print(f"Prepared {archive}\nSHA-256: {digest(archive)}")
    return archive


def build_platform(snapshot, stage, selected):
    # Never reuse the caller's target directory or implicit cross-compilation target.
    env = os.environ.copy()
    env["CARGO_TARGET_DIR"] = str(snapshot / "target")
    env.pop("CARGO_BUILD_TARGET", None)
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    build = [sys.executable, snapshot / "scripts/dev.py", "build", "--platform", selected, "--locked"]
    if selected == "android":
        command(*build, "--package", cwd=snapshot, env=env)
        aar = snapshot / "bindings/android/build/outputs/aar/securefile-android-release.aar"
        with zipfile.ZipFile(aar) as bundle:
            for abi in dev.ANDROID_ABIS:
                if f"jni/{abi}/libsecurefile.so" not in bundle.namelist():
                    raise RuntimeError(f"AAR is missing native ABI {abi}.")
        copy_file(aar, stage / "android" / aar.name)
        shutil.copytree(snapshot / "bindings/android/src/main/jniLibs", stage / "native")
        return "android"
    if selected == "ios":
        command(*build, cwd=snapshot, env=env)
        shutil.copytree(snapshot / "dist/ios/SecureFile.xcframework", stage / "ios/SecureFile.xcframework")
        for target in dev.IOS_TARGETS:
            copy_file(snapshot / f"target/{target}/release/libsecurefile.a", stage / f"native/{target}/libsecurefile.a")
        return "ios"
    host = command("rustc", "-vV", cwd=snapshot, capture=True, env=env)
    target = next(line.split(": ", 1)[1] for line in host.splitlines() if line.startswith("host: "))
    if selected == "windows" and not target.endswith("-msvc"):
        raise RuntimeError("Windows release bundles require an MSVC Rust toolchain; MinGW builds are source-only.")
    command("cargo", "test", "--locked", "--all-features", "--all-targets", cwd=snapshot, env=env)
    command(*build, cwd=snapshot, env=env)
    names = ("securefile.dll", "securefile.dll.lib", "securefile.lib") if selected == "windows" else ("libsecurefile.dylib", "libsecurefile.a")
    for name in names:
        copy_file(snapshot / "target/release" / name, stage / "native" / name)
    classes = snapshot / "java-classes"
    classes.mkdir()
    sources = sorted((snapshot / "bindings/java/src/main/java").rglob("*.java"))
    command("javac", "--release", "8", "-d", classes, *sources, cwd=snapshot, env=env)
    (stage / "java").mkdir()
    command("jar", "cf", stage / "java/securefile.jar", "-C", classes, ".", cwd=snapshot, env=env)
    return target


def prepare(args):
    selected = dev.select_platform(args.platform) if args.platform != "source" else "source"
    if selected == "linux":
        raise RuntimeError("Linux has no production backend; select source or build on Windows/macOS.")
    dev.require_tools("git")
    if command("git", "status", "--porcelain", capture=True):
        raise RuntimeError("Commit or stash source changes before preparing a release (including Cargo.lock).")
    commit = command("git", "rev-parse", "HEAD", capture=True)
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="securefile-release-") as temporary:
        work = Path(temporary)
        # git archive applies working-tree conversion, including a Windows
        # runner's core.autocrlf. Use identical snapshot bytes on every host.
        command("git", "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                "archive", "--format=zip", "-o", work / "source.zip", "HEAD")
        snapshot = work / "source"
        with zipfile.ZipFile(work / "source.zip") as source:
            source.extractall(snapshot)
        version = package_version(snapshot)
        lock = snapshot / "Cargo.lock"
        if not lock.is_file():
            raise RuntimeError("Generate, review and commit Cargo.lock before releasing: cargo generate-lockfile")
        lock_sha256 = digest(lock)
        stage = work / "bundle"
        stage.mkdir()
        if selected == "source":
            shutil.copytree(snapshot, stage / "source")
            target = "source"
        else:
            for name in ("include", "bindings"):
                shutil.copytree(snapshot / name, stage / name)
            for name in ("README.md", "LICENSE", "RELEASING.md", "CONSUMING.md", "Cargo.lock"):
                copy_file(snapshot / name, stage / name)
            target = build_platform(snapshot, stage, selected)
        if digest(lock) != lock_sha256:
            raise RuntimeError("Cargo.lock changed during the release build; no bundle was created.")
        metadata = {"version": version, "source_commit": commit,
                    "lock_sha256": lock_sha256, "target": target}
        archive_bundle(stage, output, f"securefile-{version}-{target}", metadata)


def inspect_bundle(path):
    checksum = Path(str(path) + ".sha256")
    if checksum.read_text(encoding="ascii").strip() != f"{digest(path)}  {path.name}":
        raise RuntimeError(f"Checksum mismatch for {path}.")
    with zipfile.ZipFile(path) as bundle:
        metadata = json.loads(bundle.read("release-manifest.json"))
        names = bundle.namelist()
        if len(set(names)) != len(names) or set(names) != set(metadata["files"]) | {"release-manifest.json"}:
            raise RuntimeError(f"Invalid file manifest in {path}.")
        for name, expected in metadata["files"].items():
            if hashlib.sha256(bundle.read(name)).hexdigest() != expected:
                raise RuntimeError(f"Manifest checksum mismatch: {name}")
    expected_name = f'securefile-{metadata["version"]}-{metadata["target"]}.zip'
    if path.name != expected_name:
        raise RuntimeError(f"Expected asset filename {expected_name}.")
    return metadata


def release_marker(metadata):
    return f'<!-- securefile:{metadata["version"]}:{metadata["source_commit"]}:{metadata["lock_sha256"]} -->'


def gh(*args, capture=False):
    env = os.environ.copy()
    env["GH_HOST"] = "github.com"
    return command("gh", *args, capture=capture, env=env)


def release_notes(metadata, notes_path):
    body = (f"SecureFile {metadata['version']}\n\nSource commit: `{metadata['source_commit']}`\n\n"
            "Download a target archive and its .sha256 checksum. Each bundle includes a file manifest.\n"
            "See CONSUMING.md inside the archive for setup. Mobile runtime validation is separate from building.\n\n"
            + release_marker(metadata))
    if notes_path:
        body += "\n\n" + Path(notes_path).read_text(encoding="utf-8")
    return body


def replace_release(tag, current, paths, body, version):
    if current.get("isImmutable"):
        raise RuntimeError("GitHub marks this release immutable; use a new version instead.")
    supplied = {asset.name for path in paths for asset in (path, Path(str(path) + ".sha256"))}
    missing = {asset["name"] for asset in current["assets"]} - supplied
    if missing:
        raise RuntimeError("Replacement requires bundles covering every existing asset. Missing: " + ", ".join(sorted(missing)))
    with tempfile.TemporaryDirectory(prefix="securefile-notes-") as temporary:
        notes = Path(temporary) / "notes.md"
        notes.write_text(body, encoding="utf-8")
        # Hide the release while assets are replaced so consumers cannot download a mixed set.
        gh("release", "edit", tag, "--repo", REPOSITORY, "--draft=true",
           "--title", f"SecureFile {version}", "--notes-file", notes,
           "--prerelease=" + str("-" in version).lower())


def upload(args):
    paths = [Path(item).resolve() for item in args.assets]
    manifests = [inspect_bundle(path) for path in paths]
    metadata = manifests[0]
    marker = release_marker(metadata)
    if any(release_marker(item) != marker for item in manifests):
        details = "\n".join(
            f"  {path.name}: version={item['version']}, source_commit={item['source_commit']}, "
            f"lock_sha256={item['lock_sha256']}" for path, item in zip(paths, manifests))
        raise RuntimeError("All bundles must have the same version, source commit and Cargo.lock.\n" + details)
    if len({path.name for path in paths}) != len(paths):
        raise RuntimeError("Duplicate asset names were supplied.")
    body = release_notes(metadata, args.notes)
    dev.require_tools("gh")
    tag = "v" + metadata["version"]
    # Preflight also diagnoses an inaccessible or completely empty destination repo.
    repository = json.loads(gh("api", f"repos/{REPOSITORY}", capture=True))
    gh("api", f'repos/{REPOSITORY}/commits/{repository["default_branch"]}', capture=True)
    releases = json.loads(gh("release", "list", "--repo", REPOSITORY, "--limit", "1000", "--json", "tagName", capture=True))
    exists = any(item["tagName"] == tag for item in releases)
    if exists:
        release = json.loads(gh("release", "view", tag, "--repo", REPOSITORY, "--json", "isDraft,isImmutable,body,assets", capture=True))
        if args.replace:
            replace_release(tag, release, paths, body, metadata["version"])
        elif not release["isDraft"] or marker not in release["body"]:
            raise RuntimeError("Existing release is published or belongs to different source/lock metadata.")
    else:
        with tempfile.TemporaryDirectory(prefix="securefile-notes-") as temporary:
            notes = Path(temporary) / "notes.md"
            notes.write_text(body, encoding="utf-8")
            gh("release", "create", tag, "--repo", REPOSITORY, "--draft", "--title", f"SecureFile {metadata['version']}",
               "--target", repository["default_branch"], "--notes-file", notes,
               *(("--prerelease",) if "-" in metadata["version"] else ()))
        release = {"assets": []}
    existing = {item["name"] for item in release["assets"]}
    for path in paths:
        for asset in (path, Path(str(path) + ".sha256")):
            if args.replace:
                gh("release", "upload", tag, asset, "--repo", REPOSITORY, "--clobber")
            elif asset.name in existing:
                with tempfile.TemporaryDirectory(prefix="securefile-asset-") as temporary:
                    gh("release", "download", tag, "--repo", REPOSITORY, "--pattern", asset.name, "--dir", temporary)
                    if digest(Path(temporary) / asset.name) != digest(asset):
                        raise RuntimeError(f"Remote asset differs: {asset.name}. Use a new version; assets are never overwritten.")
            else:
                gh("release", "upload", tag, asset, "--repo", REPOSITORY)
    if args.publish:
        # Keep the release private as a draft until every asset/checksum upload succeeds.
        gh("release", "edit", tag, "--repo", REPOSITORY, "--draft=false")
        print(f"Published: https://github.com/{REPOSITORY}/releases/tag/{tag}")
    else:
        print(f"Draft ready: https://github.com/{REPOSITORY}/releases (tag {tag}). Review assets and publish on GitHub.")


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("check-tag", help="Require release-VERSION to match Cargo.toml")
    validate.add_argument("tag", help="Source repository tag, for example release-0.1.0")
    validate.set_defaults(action=check_tag)
    build = commands.add_parser("prepare", help="Build from committed source and create a local archive/checksum")
    build.add_argument("--platform", choices=("host", "windows", "macos", "android", "ios", "source"), default="host")
    build.add_argument("--output", default=str(ROOT / "dist/releases"))
    build.set_defaults(action=prepare)
    publish = commands.add_parser("upload", help="Create/resume a draft in the fixed release repository")
    publish.add_argument("assets", nargs="+", help="Prepared .zip files; adjacent .zip.sha256 files are required")
    publish.add_argument("--notes", help="UTF-8 Markdown notes (used when creating the draft)")
    publish.add_argument("--publish", action="store_true", help="Publish the draft only after all supplied assets upload successfully")
    publish.add_argument("--replace", action="store_true", help="Replace an existing mutable release; requires bundles covering all existing assets")
    publish.set_defaults(action=upload)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        args.action(args)
    except subprocess.CalledProcessError as error:
        print(f"Command failed (exit {error.returncode}).", file=sys.stderr)
        return error.returncode if error.returncode > 0 else 1
    except (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
