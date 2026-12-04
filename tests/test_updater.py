import hashlib
import io
import json
import subprocess
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

import updater


class TestVersionParsing(unittest.TestCase):
    def test_parse_version_comparisons(self) -> None:
        self.assertEqual(updater.parse_version("v1.2.0"), (1, 2, 0))
        self.assertEqual(updater.parse_version("1.2.0"), (1, 2, 0))
        self.assertGreater(updater.parse_version("v2.0.0"), updater.parse_version("1.3.0"))
        self.assertGreater(updater.parse_version("2.0.0"), updater.parse_version("1.9.9"))
        self.assertEqual(updater.parse_version("invalid"), (0,))


class TestUpdateChecks(unittest.TestCase):
    def test_check_for_updates_release_available(self) -> None:
        payload = json.dumps(
            {
                "tag_name": "v9.9.9",
                "html_url": "https://github.com/HakanBabus/QuickGrab/releases/tag/v9.9.9",
                "body": "Major release improvements",
            }
        ).encode("utf-8")
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value.read.return_value = payload

        with mock.patch.object(updater.urllib.request, "urlopen", return_value=fake_resp):
            info = updater.check_for_updates()

        self.assertTrue(info.available)
        self.assertEqual(info.latest_version, "9.9.9")
        self.assertEqual(info.method, "release")
        self.assertIn("Major release", info.release_notes)

    def test_check_for_updates_release_up_to_date(self) -> None:
        payload = json.dumps({"tag_name": f"v{updater.APP_VERSION}"}).encode("utf-8")
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value.read.return_value = payload

        with mock.patch.object(updater.urllib.request, "urlopen", return_value=fake_resp):
            info = updater.check_for_updates()

        self.assertFalse(info.available)
        self.assertEqual(info.method, "release")

    def test_check_for_updates_falls_back_to_git_commit_on_404(self) -> None:
        err_404 = urllib.error.HTTPError("url", 404, "Not Found", {}, None)
        commit_payload = json.dumps({"sha": "abcdef1234567890"}).encode("utf-8")
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value.read.return_value = commit_payload

        with (
            mock.patch.object(updater.urllib.request, "urlopen", side_effect=[err_404, fake_resp]),
            mock.patch.object(updater, "_get_local_git_sha", return_value="11111112222222"),
        ):
            info = updater.check_for_updates()

        self.assertTrue(info.available)
        self.assertEqual(info.method, "git")
        self.assertEqual(info.latest_version, "abcdef1")


class TestApplyUpdateAndSecurity(unittest.TestCase):
    def test_apply_zip_preserves_user_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            app_dir = Path(tmpdir)
            (app_dir / "config.json").write_text('{"keep": true}', encoding="utf-8")
            (app_dir / "history.json").write_text('[{"title": "kept"}]', encoding="utf-8")
            (app_dir / "queue.json").write_text('[{"url": "kept"}]', encoding="utf-8")
            (app_dir / "app.py").write_text("# old", encoding="utf-8")

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("QuickGrab-main/app.py", "# new version")
                zf.writestr("QuickGrab-main/config.json", '{"overwrite": true}')
                zf.writestr("QuickGrab-main/queue.json", '[]')
                zf.writestr("QuickGrab-main/new_module.py", "X = 1")

            count = updater._apply_zip_bytes(buf.getvalue(), app_dir)
            self.assertGreaterEqual(count, 2)
            self.assertEqual((app_dir / "app.py").read_text(encoding="utf-8"), "# new version")
            self.assertEqual((app_dir / "new_module.py").read_text(encoding="utf-8"), "X = 1")
            self.assertEqual((app_dir / "config.json").read_text(encoding="utf-8"), '{"keep": true}')
            self.assertEqual((app_dir / "history.json").read_text(encoding="utf-8"), '[{"title": "kept"}]')
            self.assertEqual((app_dir / "queue.json").read_text(encoding="utf-8"), '[{"url": "kept"}]')

    def test_zip_slip_path_traversal_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            app_dir = Path(tmpdir) / "app"
            app_dir.mkdir()

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("../../escaped.txt", "pwned")

            with self.assertRaises(ValueError):
                updater._apply_zip_bytes(buf.getvalue(), app_dir)
            self.assertFalse((Path(tmpdir) / "escaped.txt").exists())

    def test_sha256sums_parser_and_pe_verification(self) -> None:
        fake_hash = hashlib.sha256(b"hello").hexdigest()
        sums = f"{fake_hash}  QuickGrab-Setup.exe\n"
        self.assertEqual(updater._parse_sha256sums(sums, "QuickGrab-Setup.exe"), fake_hash)
        self.assertIsNone(updater._parse_sha256sums(sums, "other.exe"))

        with tempfile.TemporaryDirectory() as tmpdir:
            valid_pe = Path(tmpdir) / "valid.exe"
            valid_pe.write_bytes(b"MZ" + b"\x00" * (updater.MIN_INSTALLER_BYTES + 10))
            self.assertTrue(updater._verify_pe_executable(valid_pe))

            bad_pe = Path(tmpdir) / "bad.exe"
            bad_pe.write_bytes(b"<html>not an exe</html>")
            self.assertFalse(updater._verify_pe_executable(bad_pe))

    def test_apply_update_git_fast_forward(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            app_dir = Path(tmpdir)
            (app_dir / ".git").mkdir()

            ok_proc = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="Updating abc..def\nFast-forward", stderr=""
            )
            with (
                mock.patch.object(updater.shutil, "which", return_value="git"),
                mock.patch.object(updater.subprocess, "run", return_value=ok_proc),
                mock.patch.object(updater, "_sync_requirements") as mock_sync,
            ):
                ok, msg, needs_restart = updater.apply_update(app_dir)

            self.assertTrue(ok)
            self.assertTrue(needs_restart)
            self.assertIn("updated", msg.lower())
            mock_sync.assert_called_once_with(app_dir)


if __name__ == "__main__":
    unittest.main()
