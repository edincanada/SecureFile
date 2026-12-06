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

"""Check orchestration and failure handling without requiring native toolchains."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("securefile_dev", Path(__file__).parents[1] / "dev.py")
dev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dev)


class DeveloperScriptsTests(unittest.TestCase):
    def invoke(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return dev.main(list(args))

    def test_incompatible_host_fails_before_running_tools(self):
        with patch.object(dev, "host_platform", return_value="windows"), patch.object(dev, "run") as run:
            for platform in ("macos", "ios", "linux"):
                with self.subTest(platform=platform):
                    self.assertEqual(self.invoke("build", "--platform", platform), 1)
            run.assert_not_called()

    def test_host_release_build_enables_jvm_and_apple_minimum(self):
        with patch.object(dev, "host_platform", return_value="macos"), \
                patch.object(dev, "require_tools"), patch.object(dev, "run") as run, \
                patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.invoke("build"), 0)
            self.assertIn("jvm", run.call_args.args)
            self.assertEqual(run.call_args.kwargs["env"]["MACOSX_DEPLOYMENT_TARGET"], "11.0")

    def test_ios_uses_existing_packaging_script_on_mac(self):
        with patch.object(dev, "host_platform", return_value="macos"), \
                patch.object(dev, "require_tools"), patch.object(dev, "run") as run:
            self.assertEqual(self.invoke("build", "--platform", "ios"), 0)
            run.assert_called_once_with("bash", dev.ROOT / "scripts" / "build-ios.sh")

    def test_android_build_covers_all_abis_before_packaging(self):
        with patch.object(dev, "require_tools"), patch.object(dev, "run") as run:
            self.assertEqual(self.invoke("build", "--platform", "android", "--package"), 0)
            commands = [call.args for call in run.call_args_list]
            for abi in dev.ANDROID_ABIS:
                self.assertIn(abi, commands[0])
            self.assertEqual(commands[0][2:4], ("--platform", "23"))
            self.assertNotIn("-p", commands[0])
            self.assertEqual(commands[1], ("gradle", "assembleRelease"))
            self.assertEqual(run.call_args_list[1].kwargs["cwd"], dev.ANDROID)

    def test_failed_android_native_build_never_packages(self):
        failure = subprocess.CalledProcessError(7, ["cargo", "ndk"])
        with patch.object(dev, "require_tools"), patch.object(dev, "run", side_effect=failure) as run:
            self.assertEqual(self.invoke("build", "--platform", "android", "--package"), 7)
            self.assertEqual(run.call_count, 1)

    def test_android_device_tests_build_native_library_first(self):
        with patch.object(dev, "require_tools"), patch.object(dev, "run") as run:
            self.assertEqual(self.invoke("test-android"), 0)
            self.assertEqual(run.call_args_list[0].args[:2], ("cargo", "ndk"))
            self.assertEqual(run.call_args_list[1].args, ("gradle", "connectedDebugAndroidTest"))

    def test_unit_and_all_tests_are_distinct(self):
        with patch.object(dev, "require_tools"), patch.object(dev, "run") as run:
            self.assertEqual(self.invoke("test", "--unit"), 0)
            self.assertIn("--lib", run.call_args.args)
            self.assertEqual(self.invoke("test"), 0)
            self.assertIn("--all-targets", run.call_args.args)
            self.assertNotIn("--lib", run.call_args.args)

    def test_missing_tool_has_actionable_error_and_runs_nothing(self):
        output = io.StringIO()
        with patch.object(dev.shutil, "which", return_value=None), patch.object(dev, "run") as run, \
                redirect_stderr(output):
            self.assertEqual(dev.main(["coverage"]), 1)
            self.assertIn("rustup", output.getvalue())
            run.assert_not_called()

    def test_mobile_coverage_setup_is_rejected_without_installation(self):
        with patch.object(dev, "run") as run:
            self.assertEqual(self.invoke("setup", "--platform", "android", "--coverage"), 1)
            run.assert_not_called()

    def test_android_setup_installs_targets_and_tool(self):
        with patch.object(dev, "require_tools"), patch.object(dev, "run") as run:
            self.assertEqual(self.invoke("setup", "--platform", "android"), 0)
            self.assertEqual(run.call_args_list[0].args, ("rustup", "target", "add", *dev.ANDROID_TARGETS))
            self.assertEqual(run.call_args_list[1].args, ("cargo", "install", "cargo-ndk", "--locked"))

    def test_failed_tests_stop_coverage_before_reports(self):
        failure = subprocess.CalledProcessError(101, ["cargo", "llvm-cov"])
        with patch.object(dev, "require_tools"), \
                patch.object(dev, "run", side_effect=[None, failure]) as run:
            self.assertEqual(self.invoke("coverage"), 101)
            self.assertEqual(run.call_count, 2)
            self.assertNotIn("report", run.call_args.args)

    def test_coverage_generates_all_formats_and_appends_ci_summary(self):
        def fake_run(*command, **kwargs):
            if kwargs.get("stdout"):
                kwargs["stdout"].write("TOTAL 80.00%\n")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            summary = root / "github-summary.md"
            summary.write_text("Existing summary\n", encoding="utf-8")
            with patch.object(dev, "ROOT", root), patch.object(dev, "require_tools"), \
                    patch.object(dev, "run", side_effect=fake_run) as run, \
                    patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                self.assertEqual(self.invoke("coverage"), 0)
            commands = [call.args for call in run.call_args_list]
            self.assertEqual(commands[0], ("cargo", "llvm-cov", "clean", "--workspace"))
            self.assertIn("--all-features", commands[1])
            self.assertIn("--all-targets", commands[1])
            self.assertIn("--lcov", commands[3])
            self.assertIn("--html", commands[4])
            self.assertEqual((root / "coverage" / "summary.txt").read_text(), "TOTAL 80.00%\n")
            contents = summary.read_text(encoding="utf-8")
            self.assertTrue(contents.startswith("Existing summary\n"))
            self.assertIn("TOTAL 80.00%", contents)
            self.assertIn(dev.COVERAGE_NOTE, contents)

    def test_coverage_exclusions_handle_windows_and_unix_paths(self):
        for path in ("src/tests.rs", "/repo/src/tests.rs", r"C:\repo\src\tests.rs", "tests/native.rs", "build.rs"):
            with self.subTest(path=path):
                self.assertIsNotNone(re.search(dev.COVERAGE_EXCLUDE, path))
        for path in ("src/lib.rs", "/repo/src/platform.rs", r"C:\repo\src\ffi.rs", "src/java.rs"):
            with self.subTest(path=path):
                self.assertIsNone(re.search(dev.COVERAGE_EXCLUDE, path))

    def test_vscode_tasks_resolve_to_valid_shared_commands(self):
        text = (dev.ROOT / ".vscode" / "tasks.json").read_text(encoding="utf-8")
        # VS Code accepts JSONC; remove only the leading license block for json.loads.
        text = re.sub(r"\A/\*.*?\*/\s*", "", text, count=1, flags=re.DOTALL)
        config = json.loads(text)
        labels = set()
        defaults = set()
        for task in config["tasks"]:
            with self.subTest(task=task["label"]):
                self.assertNotIn(task["label"], labels)
                labels.add(task["label"])
                self.assertEqual(task["type"], "process")
                self.assertEqual(task["command"], "python3")
                self.assertEqual(task["windows"]["command"], "python")
                self.assertEqual(task["options"]["cwd"], "${workspaceFolder}")
                if task["args"][0].endswith("/scripts/dev.py"):
                    args = dev.parser().parse_args(task["args"][1:])
                    self.assertTrue(callable(args.action))
                group = task.get("group")
                if isinstance(group, dict) and group.get("isDefault"):
                    self.assertNotIn(group["kind"], defaults)
                    defaults.add(group["kind"])
        self.assertEqual(defaults, {"build", "test"})

    def test_runner_uses_repository_cwd_and_propagates_failure(self):
        # A real subprocess validates the wrapper independently of the caller's cwd.
        with tempfile.TemporaryDirectory() as directory:
            original = Path.cwd()
            try:
                os.chdir(directory)
                with redirect_stdout(io.StringIO()):
                    with self.assertRaises(subprocess.CalledProcessError) as caught:
                        dev.run(sys.executable, "-c", "import sys; sys.exit(23)")
                self.assertEqual(caught.exception.returncode, 23)
                with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
                    with redirect_stdout(io.StringIO()):
                        dev.run(sys.executable, "-c", "from pathlib import Path; print(Path.cwd())", stdout=output)
                    output.seek(0)
                    self.assertEqual(Path(output.read().strip()), dev.ROOT)
            finally:
                os.chdir(original)


if __name__ == "__main__":
    unittest.main()
