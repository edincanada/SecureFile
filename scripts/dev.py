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

"""Shared SecureFile build, test and coverage commands (Python 3.10+, stdlib only)."""

import argparse
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "bindings" / "android"
PLATFORMS = ("host", "windows", "macos", "linux", "android", "ios")
ANDROID_TARGETS = (
    "aarch64-linux-android", "armv7-linux-androideabi",
    "x86_64-linux-android", "i686-linux-android",
)
ANDROID_ABIS = ("arm64-v8a", "armeabi-v7a", "x86_64", "x86")
IOS_TARGETS = ("aarch64-apple-ios", "aarch64-apple-ios-sim", "x86_64-apple-ios")
COVERAGE_EXCLUDE = r"(^|[/\\])(tests[/\\]|src[/\\]tests\.rs$|build\.rs$)"
COVERAGE_NOTE = (
    "Production Rust sources only; test code and build.rs are excluded. "
    "C shims and language bindings are not measured. Apple Keychain integration "
    "requires a signed host and is skipped unless SECUREFILE_TEST_KEYCHAIN is set."
)


def host_platform():
    name = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}.get(platform.system())
    if name is None:
        raise RuntimeError("This script requires Windows, macOS or Linux.")
    return name


def select_platform(requested):
    host = host_platform()
    selected = host if requested == "host" else requested
    if selected in ("windows", "macos", "linux") and selected != host:
        raise RuntimeError(f"Build {selected} on a {selected} host; current host is {host}.")
    if selected == "ios" and host != "macos":
        raise RuntimeError("iOS builds require a macOS host with full Xcode installed.")
    return selected


def require_tools(*names):
    hints = {
        "cargo": "Install Rust through rustup and restart your terminal/VS Code.",
        "rustup": "Install Rust through rustup and restart your terminal/VS Code.",
        "cargo-llvm-cov": "Run: python scripts/dev.py setup --coverage",
        "cargo-ndk": "Run: python scripts/dev.py setup --platform android",
        "gradle": "Install Gradle 8.9 and JDK 17; this repository has no Gradle wrapper.",
        "xcodebuild": "Install full Xcode and select it using xcode-select.",
    }
    for name in names:
        if shutil.which(name) is None:
            raise RuntimeError(f"Required tool '{name}' was not found. {hints.get(name, 'Install it and add it to PATH.')}")


def run(*command, cwd=ROOT, env=None, stdout=None):
    command = [str(part) for part in command]
    print(f"+ {shlex.join(command)}", flush=True)
    subprocess.run(command, cwd=cwd, env=env, stdout=stdout, check=True)


def setup(args):
    selected = select_platform(args.platform)
    if args.coverage and selected in ("ios", "android"):
        raise RuntimeError("Coverage setup is for desktop host tests; omit --platform for host coverage.")
    require_tools("rustup", "cargo")
    if selected == "android":
        run("rustup", "target", "add", *ANDROID_TARGETS)
        run("cargo", "install", "cargo-ndk", "--locked")
    elif selected == "ios":
        run("rustup", "target", "add", *IOS_TARGETS)
    if args.coverage:
        run("rustup", "component", "add", "llvm-tools-preview")
        run("cargo", "install", "cargo-llvm-cov", "--locked")
    print("Rust tools prepared. Platform SDK/compiler prerequisites are listed in README.md.")


def build_android(package=False, locked=False):
    require_tools("cargo", "cargo-ndk")
    if package:
        require_tools("gradle")
    targets = [part for abi in ANDROID_ABIS for part in ("-t", abi)]
    run("cargo", "ndk", "--platform", "23", *targets,
        "-o", ANDROID / "src" / "main" / "jniLibs", "build", "--release",
        *(("--locked",) if locked else ()))
    if package:
        run("gradle", "assembleRelease", cwd=ANDROID)
        print(f"AAR output: {ANDROID / 'build' / 'outputs' / 'aar'}")


def build(args):
    selected = select_platform(args.platform)
    if args.package and selected != "android":
        raise RuntimeError("--package is only available for Android AAR builds.")
    if selected == "android":
        build_android(args.package, args.locked)
    elif selected == "ios":
        require_tools("cargo", "bash", "lipo", "xcodebuild")
        run("bash", ROOT / "scripts" / "build-ios.sh", *(("--locked",) if args.locked else ()))
    else:
        require_tools("cargo")
        env = os.environ.copy()
        if selected == "macos":
            env.setdefault("MACOSX_DEPLOYMENT_TARGET", "11.0")
        if selected == "linux":
            print("Linux builds are for format testing; no production keystore backend is provided.")
        run("cargo", "build", "--release", "--features", "jvm",
            *(("--locked",) if args.locked else ()), env=env)


def test(args):
    require_tools("cargo")
    run("cargo", "test", "--all-features", "--lib" if args.unit else "--all-targets")


def test_android(_args):
    require_tools("gradle")
    build_android()
    run("gradle", "connectedDebugAndroidTest", cwd=ANDROID)


def coverage(_args):
    require_tools("cargo", "cargo-llvm-cov")
    # Clean instrumented artifacts so repeat local runs do not merge stale profiles.
    run("cargo", "llvm-cov", "clean", "--workspace")
    run("cargo", "llvm-cov", "--all-features", "--all-targets", "--no-report")
    output = ROOT / "coverage"
    output.mkdir(exist_ok=True)
    report = ("cargo", "llvm-cov", "report", "--ignore-filename-regex", COVERAGE_EXCLUDE)
    summary = output / "summary.txt"
    with summary.open("w", encoding="utf-8") as stream:
        run(*report, stdout=stream)
    run(*report, "--lcov", "--output-path", output / "lcov.info")
    run(*report, "--html", "--output-dir", output)
    text = summary.read_text(encoding="utf-8")
    print(text)
    print(COVERAGE_NOTE)
    print(f"HTML coverage: {output / 'html' / 'index.html'}")
    github_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if github_summary:
        with Path(github_summary).open("a", encoding="utf-8") as stream:
            stream.write(f"### Rust coverage ({host_platform()})\n\n```text\n{text.rstrip()}\n```\n\n{COVERAGE_NOTE}\n")


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("setup", help="Install Rust targets/tools; requires rustup and Cargo")
    prepare.add_argument("--platform", choices=PLATFORMS, default="host")
    prepare.add_argument("--coverage", action="store_true", help="Install desktop coverage tools")
    prepare.set_defaults(action=setup)
    compile_command = commands.add_parser("build", help="Build release libraries for the selected platform")
    compile_command.add_argument("--platform", choices=PLATFORMS, default="host")
    compile_command.add_argument("--package", action="store_true", help="Also assemble the Android AAR")
    compile_command.add_argument("--locked", action="store_true", help="Require the existing Cargo.lock without updates")
    compile_command.set_defaults(action=build)
    tests = commands.add_parser("test", help="Run host Rust unit and integration tests")
    tests.add_argument("--unit", action="store_true", help="Run only library unit tests")
    tests.set_defaults(action=test)
    device = commands.add_parser("test-android", help="Build native libraries and run Android instrumentation tests")
    device.set_defaults(action=test_android)
    cov = commands.add_parser("coverage", help="Run host tests and produce summary, LCOV and HTML reports")
    cov.set_defaults(action=coverage)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        args.action(args)
    except subprocess.CalledProcessError as error:
        print(f"Command failed (exit {error.returncode}).", file=sys.stderr)
        return error.returncode if error.returncode > 0 else 1
    except (OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
