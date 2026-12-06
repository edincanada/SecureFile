# Copyright 2026 Ed Arvelaez
# Licensed under the Apache License, Version 2.0; see LICENSE.

"""Release integrity, isolation and GitHub orchestration without native SDKs or credentials."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).parents[1]))
import release


class ReleaseTests(unittest.TestCase):
    def invoke(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return release.main(list(args))

    def bundle(self, root, target="source", commit="a" * 40, version="0.1.0"):
        stage = root / ("stage-" + target)
        stage.mkdir()
        (stage / "LICENSE").write_text("test license", encoding="utf-8")
        metadata = dict(version=version, source_commit=commit, lock_sha256="b" * 64, target=target)
        with redirect_stdout(io.StringIO()):
            return release.archive_bundle(stage, root, f"securefile-{version}-{target}", metadata)

    def test_archive_roundtrip_and_corruption_detection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = self.bundle(root)
            metadata = release.inspect_bundle(archive)
            self.assertEqual(metadata["source_commit"], "a" * 40)
            self.assertIn("LICENSE", metadata["files"])
            archive.write_bytes(archive.read_bytes() + b"corrupted")
            with self.assertRaisesRegex(RuntimeError, "Checksum mismatch"):
                release.inspect_bundle(archive)

    def test_inner_manifest_is_verified_even_with_matching_outer_checksum(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            with zipfile.ZipFile(archive) as bundle:
                metadata = bundle.read("release-manifest.json")
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("release-manifest.json", metadata)
                bundle.writestr("LICENSE", "modified")
            Path(str(archive) + ".sha256").write_text(f"{release.digest(archive)}  {archive.name}\n")
            with self.assertRaisesRegex(RuntimeError, "Manifest checksum mismatch"):
                release.inspect_bundle(archive)

    def test_mixed_commits_fail_before_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = self.bundle(root)
            second = self.bundle(root, "ios", commit="c" * 40)
            error = io.StringIO()
            with patch.object(release, "gh") as gh, redirect_stderr(error):
                self.assertEqual(release.main(["upload", str(first), str(second)]), 1)
                gh.assert_not_called()
            self.assertIn(first.name, error.getvalue())
            self.assertIn(second.name, error.getvalue())
            self.assertIn("source_commit=" + "c" * 40, error.getvalue())

    def test_source_tag_must_match_the_package_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for version in ("0.1.0", "0.2.0-rc.1"):
                (root / "Cargo.toml").write_text(f'[package]\nversion = "{version}"\n')
                with patch.object(release, "ROOT", root):
                    self.assertEqual(self.invoke("check-tag", "release-" + version), 0)
                    for wrong in ("release-9.9.9", "v" + version, "release-" + version + "-extra"):
                        self.assertEqual(self.invoke("check-tag", wrong), 1)

    def test_failed_build_does_not_create_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "Cargo.toml").write_text('[package]\nversion = "0.1.0"\n')
            (root / "Cargo.lock").write_text("lock")
            for name in ("include", "bindings"):
                (root / name).mkdir()
            for name in ("README.md", "LICENSE", "RELEASING.md", "CONSUMING.md"):
                (root / name).write_text("test")
            self.init_repo(root)
            with patch.object(release, "ROOT", root), patch.object(release.dev, "select_platform", return_value="windows"), \
                    patch.object(release, "build_platform", side_effect=RuntimeError("build failed")):
                self.assertEqual(self.invoke("prepare", "--output", str(root / "output")), 1)
            self.assertEqual(list((root / "output").glob("*.zip")), [])

    def init_repo(self, root):
        for args in (("init", "-q"), ("config", "core.autocrlf", "false"), ("add", "."),
                     ("-c", "user.name=Release Test", "-c", "user.email=release@example.invalid", "commit", "-qm", "fixture")):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("git"), "Git needed for snapshot integration")
    def test_prepare_source_uses_committed_snapshot_from_any_working_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            (root / "Cargo.toml").write_text('[package]\nname = "securefile"\nversion = "1.2.3-rc.1"\n')
            (root / "Cargo.lock").write_text("reviewed lockfile")
            (root / ".gitignore").write_text("secret.txt\n")
            self.init_repo(root)
            (root / "secret.txt").write_text("not packaged")
            with patch.object(release, "ROOT", root):
                self.assertEqual(self.invoke("prepare", "--platform", "source", "--output", str(Path(temporary) / "output")), 0)
            archive = Path(temporary) / "output/securefile-1.2.3-rc.1-source.zip"
            metadata = release.inspect_bundle(archive)
            self.assertIn("source/Cargo.lock", metadata["files"])
            self.assertNotIn("source/secret.txt", metadata["files"])
            self.assertEqual(metadata["lock_sha256"], release.digest(root / "Cargo.lock"))
            (root / "untracked.txt").write_text("dirty")
            with patch.object(release, "ROOT", root):
                self.assertEqual(self.invoke("prepare", "--platform", "source", "--output", str(Path(temporary) / "other")), 1)

    def test_missing_lock_fails_without_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "Cargo.toml").write_text('[package]\nversion = "0.1.0"\n')
            self.init_repo(root)
            with patch.object(release, "ROOT", root):
                self.assertEqual(self.invoke("prepare", "--platform", "source", "--output", str(root / "output")), 1)
            self.assertEqual(list((root / "output").glob("*.zip")), [])

    @unittest.skipUnless(shutil.which("git"), "Git needed for snapshot integration")
    def test_source_and_native_lock_hashes_match_across_git_line_endings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            lock = b'version = 4\n\n# reviewed dependency graph\n'
            (root / "Cargo.toml").write_bytes(b'[package]\nversion = "0.1.0"\n')
            (root / "Cargo.lock").write_bytes(lock)
            for name in ("include", "bindings"):
                (root / name).mkdir()
                (root / name / "fixture.txt").write_text("fixture")
            for name in ("README.md", "LICENSE", "RELEASING.md", "CONSUMING.md"):
                (root / name).write_text("fixture")
            self.init_repo(root)
            manifests = []
            for index, (selected, autocrlf) in enumerate((("source", "false"), ("source", "true"), ("windows", "true"))):
                with self.subTest(platform=selected, autocrlf=autocrlf):
                    # Apply conversion during checkout, rather than changing how
                    # Git interprets files already written under another setting.
                    checkout = Path(temporary) / f"checkout-{index}"
                    subprocess.run(["git", "clone", "-q", "-c", f"core.autocrlf={autocrlf}",
                                    str(root), str(checkout)], check=True, capture_output=True)
                    self.assertEqual((checkout / "Cargo.lock").read_bytes(),
                                     lock.replace(b"\n", b"\r\n") if autocrlf == "true" else lock)
                    output = Path(temporary) / f"output-{index}"
                    with patch.object(release, "ROOT", checkout), \
                            patch.object(release.dev, "select_platform", return_value=selected), \
                            patch.object(release, "build_platform", return_value="x86_64-pc-windows-msvc"):
                        error = io.StringIO()
                        with redirect_stdout(io.StringIO()), redirect_stderr(error):
                            result = release.main(["prepare", "--platform", selected, "--output", str(output)])
                        self.assertEqual(result, 0, error.getvalue())
                    archive = next(output.glob("*.zip"))
                    manifests.append(release.inspect_bundle(archive))
                    with zipfile.ZipFile(archive) as bundle:
                        self.assertEqual(bundle.read("source/Cargo.lock" if selected == "source" else "Cargo.lock"), lock)
            self.assertEqual(len({release.release_marker(item) for item in manifests}), 1)

    def test_build_cannot_change_the_release_lockfile(self):
        def change_lock(snapshot, stage, selected):
            (snapshot / "Cargo.lock").write_text("changed lockfile")
            return "x86_64-pc-windows-msvc"

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "repo"
            root.mkdir()
            (root / "Cargo.toml").write_text('[package]\nversion = "0.1.0"\n')
            (root / "Cargo.lock").write_text("reviewed lockfile")
            for name in ("include", "bindings"):
                (root / name).mkdir()
                (root / name / "fixture.txt").write_text("fixture")
            for name in ("README.md", "LICENSE", "RELEASING.md", "CONSUMING.md"):
                (root / name).write_text("fixture")
            self.init_repo(root)
            output = Path(temporary) / "output"
            with patch.object(release, "ROOT", root), \
                    patch.object(release.dev, "select_platform", return_value="windows"), \
                    patch.object(release, "build_platform", side_effect=change_lock):
                self.assertEqual(self.invoke("prepare", "--output", str(output)), 1)
            self.assertEqual(list(output.iterdir()), [])

    def test_new_release_is_draft_in_fixed_repository_and_uploads_checksum(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary), version="1.0.0-rc.1")
            responses = [json.dumps({"default_branch": "main"}), "{}", "[]", None, None, None]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", str(archive)), 0)
            calls = [call.args for call in gh.call_args_list]
            create = next(call for call in calls if call[:2] == ("release", "create"))
            self.assertIn("--draft", create)
            self.assertIn("--prerelease", create)
            self.assertIn(release.REPOSITORY, create)
            uploads = [call for call in calls if call[:2] == ("release", "upload")]
            self.assertEqual(len(uploads), 2)
            self.assertTrue(str(uploads[1][3]).endswith(".zip.sha256"))
            self.assertFalse(any("--clobber" in call for call in calls))
            self.assertFalse(any(call[:2] == ("release", "edit") for call in calls))

    def test_publish_happens_only_after_all_archives_and_checksums_upload(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.bundle(root)
            ios = self.bundle(root, target="ios")
            responses = [json.dumps({"default_branch": "main"}), "{}", "[]", None,
                         None, None, None, None, None]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", "--publish", str(source), str(ios)), 0)
            calls = [call.args for call in gh.call_args_list]
            self.assertEqual(sum(call[:2] == ("release", "upload") for call in calls), 4)
            self.assertEqual(calls[-1], ("release", "edit", "v0.1.0", "--repo", release.REPOSITORY, "--draft=false"))

    def test_upload_failure_leaves_draft_unpublished(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            responses = [json.dumps({"default_branch": "main"}), "{}", "[]", None, None,
                         subprocess.CalledProcessError(7, ["gh", "release", "upload"])]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", "--publish", str(archive)), 7)
            self.assertFalse(any(call.args[:2] == ("release", "edit") for call in gh.call_args_list))

    def test_publish_failure_returns_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            responses = [json.dumps({"default_branch": "main"}), "{}", "[]", None, None, None,
                         subprocess.CalledProcessError(8, ["gh", "release", "edit"])]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses):
                self.assertEqual(self.invoke("upload", "--publish", str(archive)), 8)

    def test_published_or_mismatched_draft_is_never_modified(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            for draft in (False, True):
                responses = [json.dumps({"default_branch": "main"}), "{}", '[{"tagName":"v0.1.0"}]',
                             json.dumps({"isDraft": draft, "body": "another source", "assets": []})]
                with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                    self.assertEqual(self.invoke("upload", str(archive)), 1)
                self.assertEqual(gh.call_count, 4)

    def test_replace_redrafts_existing_release_and_publishes_after_all_assets(self):
        for draft in (False, True):
            with self.subTest(draft=draft), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = self.bundle(root, commit="c" * 40)
                ios = self.bundle(root, target="ios", commit="c" * 40)
                assets = [{"name": asset.name} for path in (source, ios)
                          for asset in (path, Path(str(path) + ".sha256"))]
                current = dict(isDraft=draft, isImmutable=False, body="old notes", assets=assets)
                responses = [json.dumps({"default_branch": "main"}), "{}", '[{"tagName":"v0.1.0"}]',
                             json.dumps(current)]
                new_notes = []
                def github(*args, capture=False):
                    if responses:
                        return responses.pop(0)
                    if "--notes-file" in args:
                        new_notes.append(Path(args[args.index("--notes-file") + 1]).read_text(encoding="utf-8"))
                with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=github) as gh:
                    self.assertEqual(self.invoke("upload", "--replace", "--publish", str(source), str(ios)), 0)
                calls = [call.args for call in gh.call_args_list]
                self.assertIn("--draft=true", calls[4])
                self.assertIn("--prerelease=false", calls[4])
                self.assertIn("c" * 40, new_notes[0])
                self.assertIn(release.release_marker(release.inspect_bundle(source)), new_notes[0])
                self.assertEqual(len(calls[5:-1]), 4)
                for call in calls[5:-1]:
                    self.assertEqual(call[:2], ("release", "upload"))
                    self.assertIn("--clobber", call)
                self.assertEqual(calls[-1], ("release", "edit", "v0.1.0", "--repo", release.REPOSITORY, "--draft=false"))

    def test_replace_also_creates_a_first_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            responses = [json.dumps({"default_branch": "main"}), "{}", "[]", None, None, None, None]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", "--replace", "--publish", str(archive)), 0)
            calls = [call.args for call in gh.call_args_list]
            self.assertEqual(calls[3][:2], ("release", "create"))
            self.assertIn("--draft", calls[3])
            self.assertIn("--clobber", calls[4])
            self.assertIn("--clobber", calls[5])
            self.assertIn("--draft=false", calls[6])

    def test_replace_rejects_immutable_or_incomplete_replacement_before_mutating(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            for current in (
                dict(isDraft=False, isImmutable=True, body="old", assets=[]),
                dict(isDraft=False, isImmutable=False, body="old", assets=[{"name": "missing-platform.zip"}]),
            ):
                responses = [json.dumps({"default_branch": "main"}), "{}", '[{"tagName":"v0.1.0"}]',
                             json.dumps(current)]
                with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                    self.assertEqual(self.invoke("upload", "--replace", "--publish", str(archive)), 1)
                self.assertEqual(gh.call_count, 4)

    def test_replace_failure_during_asset_upload_does_not_publish(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            current = dict(isDraft=False, isImmutable=False, body="old", assets=[{"name": archive.name}])
            responses = [json.dumps({"default_branch": "main"}), "{}", '[{"tagName":"v0.1.0"}]',
                         json.dumps(current), None, None,
                         subprocess.CalledProcessError(7, ["gh", "release", "upload"])]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", "--replace", "--publish", str(archive)), 7)
            self.assertIn("--draft=true", gh.call_args_list[4].args)
            self.assertFalse(any("--draft=false" in call.args for call in gh.call_args_list))

    def test_replace_failure_to_redraft_never_changes_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            current = dict(isDraft=False, isImmutable=False, body="old", assets=[])
            responses = [json.dumps({"default_branch": "main"}), "{}", '[{"tagName":"v0.1.0"}]',
                         json.dumps(current), subprocess.CalledProcessError(9, ["gh", "release", "edit"])]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", "--replace", "--publish", str(archive)), 9)
            self.assertFalse(any(call.args[:2] == ("release", "upload") for call in gh.call_args_list))

    def test_replace_verifies_every_local_bundle_before_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.bundle(root)
            ios = self.bundle(root, target="ios")
            ios.write_bytes(ios.read_bytes() + b"corruption")
            with patch.object(release, "gh") as gh:
                self.assertEqual(self.invoke("upload", "--replace", "--publish", str(source), str(ios)), 1)
                gh.assert_not_called()

    def test_replace_without_publish_leaves_a_draft(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            current = dict(isDraft=False, isImmutable=False, body="old", assets=[])
            responses = [json.dumps({"default_branch": "main"}), "{}", '[{"tagName":"v0.1.0"}]',
                         json.dumps(current), None, None, None]
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=responses) as gh:
                self.assertEqual(self.invoke("upload", "--replace", str(archive)), 0)
            self.assertIn("--draft=true", gh.call_args_list[4].args)
            self.assertFalse(any("--draft=false" in call.args for call in gh.call_args_list))

    def test_resume_compares_existing_assets_and_never_clobbers(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.bundle(Path(temporary))
            marker = release.release_marker(release.inspect_bundle(archive))
            def github(*args, capture=False):
                if args[:1] == ("api",):
                    return json.dumps({"default_branch": "main"})
                if args[:2] == ("release", "list"):
                    return '[{"tagName":"v0.1.0"}]'
                if args[:2] == ("release", "view"):
                    return json.dumps(dict(isDraft=True, body=marker, assets=[{"name": archive.name}]))
                if args[:2] == ("release", "download"):
                    shutil.copy2(archive, Path(args[-1]) / archive.name)
            with patch.object(release.dev, "require_tools"), patch.object(release, "gh", side_effect=github) as gh:
                self.assertEqual(self.invoke("upload", str(archive)), 0)
                uploads = [call for call in gh.call_args_list if call.args[:2] == ("release", "upload")]
                self.assertEqual(len(uploads), 1)  # Only the checksum was absent.

    def test_locked_flags_reach_all_platform_builds(self):
        for selected, prefix in (("windows", ("cargo", "build")), ("android", ("cargo", "ndk")), ("ios", ("bash",))):
            with self.subTest(platform=selected), patch.object(release.dev, "select_platform", return_value=selected), \
                    patch.object(release.dev, "require_tools"), patch.object(release.dev, "run") as run:
                args = ["build", "--platform", selected, "--locked"]
                parsed = release.dev.parser().parse_args(args)
                release.dev.build(parsed)
                self.assertEqual(run.call_args_list[0].args[:len(prefix)], prefix)
                self.assertIn("--locked", run.call_args_list[0].args)

    def test_build_failure_stops_before_packaging_and_strips_upload_credentials(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            failure = subprocess.CalledProcessError(9, ["python", "dev.py"])
            with patch.dict(os.environ, {"GH_TOKEN": "test-secret", "GITHUB_TOKEN": "test-secret", "CARGO_BUILD_TARGET": "wrong-target"}), \
                    patch.object(release, "command", side_effect=failure) as command:
                with self.assertRaises(subprocess.CalledProcessError):
                    release.build_platform(root, root / "stage", "ios")
                env = command.call_args.kwargs["env"]
                self.assertNotIn("GH_TOKEN", env)
                self.assertNotIn("GITHUB_TOKEN", env)
                self.assertNotIn("CARGO_BUILD_TARGET", env)
                self.assertEqual(env["CARGO_TARGET_DIR"], str(root / "target"))


if __name__ == "__main__":
    unittest.main()
