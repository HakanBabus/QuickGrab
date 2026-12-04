import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import config
from core.errors import ErrorCategory, FFmpegMissingError, classify_error, strip_ansi
from core.models import DownloadTask, TaskStatus, format_filesize
from core.storage import load_queue_file, sanitize_config, save_queue_file
from core.validators import (
    normalize_url,
    parse_rate_limit,
    validate_proxy_url,
    validate_subtitle_langs,
)


class TestPlatformDetectionAndValidation(unittest.TestCase):
    def test_all_supported_platforms(self) -> None:
        cases = {
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "YouTube",
            "https://youtu.be/dQw4w9WgXcQ": "YouTube",
            "https://m.youtube.com/shorts/abc123": "YouTube",
            "https://www.instagram.com/reel/ABC123/": "Instagram",
            "https://instagr.am/p/XYZ/": "Instagram",
            "https://www.tiktok.com/@user/video/123456": "TikTok",
            "https://vm.tiktok.com/ZMj12345/": "TikTok",
            "https://x.com/user/status/123456": "X / Twitter",
            "https://twitter.com/user/status/123456": "X / Twitter",
            "https://www.reddit.com/r/python/comments/abc/": "Reddit",
            "https://v.redd.it/abcdef123": "Reddit",
            "https://www.facebook.com/watch/?v=123": "Facebook",
            "https://fb.watch/abc123/": "Facebook",
            "https://clips.twitch.tv/FunnyClip": "Twitch",
            "https://kick.com/streamer": "Kick",
            "https://www.threads.net/@user/post/123": "Threads",
            "https://www.threads.com/@user/post/123": "Threads",
            "https://pin.it/abc123": "Pinterest",
            "https://vimeo.com/123456": "Vimeo",
            "https://dai.ly/x8abc": "Dailymotion",
            "https://www.linkedin.com/posts/user-123": "LinkedIn",
            "https://www.snapchat.com/spotlight/123": "Snapchat",
            "https://soundcloud.com/artist/track": "SoundCloud",
            "https://artist.bandcamp.com/track/song": "Bandcamp",
            "https://www.bilibili.com/video/BV123": "Bilibili",
            "https://streamable.com/abcde": "Streamable",
            "https://www.loom.com/share/abc123": "Loom",
            "https://vkvideo.ru/video-1_2": "VK",
            "https://bsky.app/profile/user/post/123": "Bluesky",
            "https://rumble.com/v123-clip.html": "Rumble",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                name, color = config.detect_platform_info(url)
                self.assertEqual(name, expected)
                self.assertTrue(color.startswith("#"))

    def test_invalid_or_unsafe_urls(self) -> None:
        self.assertIsNone(config.detect_platform(""))
        self.assertIsNone(config.detect_platform("not a url"))
        self.assertIsNone(config.detect_platform("https://example.com/video.mp4"))
        self.assertFalse(config.is_valid_url("ftp://example.com/file"))
        self.assertFalse(config.is_valid_url("file:///C:/Windows/win.ini"))
        self.assertFalse(config.is_valid_url("javascript:alert(1)"))
        self.assertFalse(config.is_valid_url("https://example.com/a b"))
        self.assertFalse(config.is_valid_url("https://localhost/video"))
        self.assertFalse(config.is_valid_url("https://example.com/" + "a" * 5000))
        self.assertTrue(config.is_valid_url("https://example.com/watch?v=1"))
        self.assertTrue(config.is_valid_url("  http://example.com/video  "))
        self.assertEqual(normalize_url(" <https://youtu.be/abc> "), "https://youtu.be/abc")

    def test_playlist_detection(self) -> None:
        self.assertTrue(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123"))
        self.assertTrue(config.is_playlist_url("https://www.youtube.com/playlist?list=PL123"))
        self.assertTrue(config.is_playlist_url("https://soundcloud.com/artist/sets/my-album"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=RDabc"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=RDMM123"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc"))
        self.assertFalse(config.is_playlist_url("not a url"))

    def test_rate_limit_proxy_and_subtitles(self) -> None:
        self.assertIsNone(parse_rate_limit(""))
        self.assertIsNone(parse_rate_limit("unlimited"))
        self.assertEqual(parse_rate_limit("5M"), 5 * 1024 * 1024)
        self.assertEqual(parse_rate_limit("500K"), 500 * 1024)
        with self.assertRaises(ValueError):
            parse_rate_limit("fast")

        self.assertEqual(validate_proxy_url(""), "")
        self.assertEqual(validate_proxy_url("socks5://127.0.0.1:1080"), "socks5://127.0.0.1:1080")
        with self.assertRaises(ValueError):
            validate_proxy_url("ftp://proxy:21")

        self.assertEqual(validate_subtitle_langs("en, tr, de"), ["en", "tr", "de"])
        self.assertEqual(validate_subtitle_langs("!!!"), ["en"])
        self.assertEqual(format_filesize(1536), "1.5 KB")
        self.assertEqual(format_filesize(5 * 1024 * 1024), "5.0 MB")


class TestErrorClassification(unittest.TestCase):
    def test_classify_common_yt_dlp_errors(self) -> None:
        cases = [
            (FFmpegMissingError("missing"), ErrorCategory.FFMPEG_MISSING),
            ("ERROR: Could not copy Chrome cookie database", ErrorCategory.COOKIE_LOCKED),
            ("ERROR: Sign in to confirm you're not a bot", ErrorCategory.RATE_LIMITED),
            ("HTTP Error 429: Too Many Requests", ErrorCategory.RATE_LIMITED),
            ("Sign in to confirm your age", ErrorCategory.AUTH_REQUIRED),
            ("Video unavailable. This video is private", ErrorCategory.UNAVAILABLE),
            ("The uploader has not made this video available in your country", ErrorCategory.GEO_BLOCKED),
            ("OSError: [Errno 28] No space left on device", ErrorCategory.DISK_FULL),
            (PermissionError("Access is denied"), ErrorCategory.PERMISSION),
            ("URLError: <urlopen error timed out>", ErrorCategory.NETWORK),
            ("Download cancelled by user.", ErrorCategory.CANCELLED),
        ]
        for err, expected_cat in cases:
            with self.subTest(expected=expected_cat):
                res = classify_error(err)
                self.assertEqual(res.category, expected_cat)
                self.assertTrue(bool(res.user_message))

    def test_strip_ansi(self) -> None:
        self.assertEqual(strip_ansi("\x1b[0;32m2.5MiB/s\x1b[0m"), "2.5MiB/s")


class TestConfigHistoryAndQueueStorage(unittest.TestCase):
    def test_config_atomic_save_and_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            dl_dir = str(Path(tmpdir) / "downloads")
            with mock.patch.object(config, "CONFIG_PATH", cfg_path):
                data = dict(
                    config.DEFAULT_CONFIG,
                    download_dir=dl_dir,
                    default_quality="1080",
                    auto_clipboard=True,
                    max_concurrent_downloads=99,  # Should clamp to 3
                )
                config.save_config(data)
                self.assertTrue(cfg_path.exists())
                loaded = config.load_config()
                self.assertEqual(loaded["default_quality"], "1080")
                self.assertEqual(loaded["download_dir"], dl_dir)
                self.assertTrue(loaded["auto_clipboard"])
                self.assertEqual(loaded["max_concurrent_downloads"], 3)

    def test_sanitize_rejects_invalid_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            defaults = dict(config.DEFAULT_CONFIG, download_dir=tmpdir)
            bad = {
                "default_quality": "9999",
                "default_format": "exe",
                "cookie_browser": "netscape",
                "rate_limit": "not-valid",
                "proxy_url": "javascript:bad",
                "max_concurrent_downloads": -5,
            }
            clean = sanitize_config(bad, defaults)
            self.assertEqual(clean["default_quality"], "best")
            self.assertEqual(clean["default_format"], "mp4")
            self.assertEqual(clean["cookie_browser"], "none")
            self.assertEqual(clean["rate_limit"], "")
            self.assertEqual(clean["proxy_url"], "")
            self.assertEqual(clean["max_concurrent_downloads"], 1)

    def test_load_config_recovers_from_corrupt_json_with_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            cfg_path.write_text("{broken json!!!", encoding="utf-8")
            default_dl = str(Path(tmpdir) / "default_dl")
            with (
                mock.patch.object(config, "CONFIG_PATH", cfg_path),
                mock.patch.dict(config.DEFAULT_CONFIG, {"download_dir": default_dl}),
            ):
                loaded = config.load_config()
                self.assertEqual(loaded["default_format"], "mp4")
                self.assertEqual(loaded["download_dir"], default_dl)
                self.assertTrue(cfg_path.with_suffix(".json.corrupt").exists())

    def test_history_concurrency_delete_and_filesize(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = Path(tmpdir) / "history.json"
            sample_file = Path(tmpdir) / "clip.mp4"
            sample_file.write_bytes(b"0" * 2048)

            with mock.patch.object(config, "HISTORY_PATH", hist_path):
                errors: list[Exception] = []

                def writer(idx: int) -> None:
                    try:
                        config.append_history(
                            {
                                "title": f"Video {idx}",
                                "url": f"https://youtu.be/{idx}",
                                "path": str(sample_file),
                            },
                            limit=50,
                        )
                    except Exception as exc:
                        errors.append(exc)

                threads = [threading.Thread(target=writer, args=(i,)) for i in range(15)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()

                self.assertEqual(errors, [])
                loaded = config.load_history()
                self.assertEqual(len(loaded), 15)
                self.assertEqual(loaded[0]["filesize_bytes"], 2048)

                target_id = loaded[0]["id"]
                self.assertTrue(config.delete_history(target_id))
                self.assertEqual(len(config.load_history()), 14)

                config.clear_history()
                self.assertFalse(hist_path.exists())

    def test_queue_persistence_recovers_in_flight_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = Path(tmpdir) / "queue.json"
            t1 = DownloadTask(url="https://youtu.be/1", platform="YouTube", status=TaskStatus.DOWNLOADING, progress=0.6)
            t2 = DownloadTask(url="https://youtu.be/2", platform="YouTube", status=TaskStatus.COMPLETED, progress=1.0)
            save_queue_file(q_path, [t1, t2])

            reloaded = load_queue_file(q_path)
            self.assertEqual(len(reloaded), 2)
            self.assertEqual(reloaded[0].status, TaskStatus.PENDING)
            self.assertEqual(reloaded[0].progress, 0.0)
            self.assertEqual(reloaded[1].status, TaskStatus.COMPLETED)

    def test_installer_version_and_silent_relaunch(self) -> None:
        iss_path = Path(__file__).resolve().parent.parent / "installer.iss"
        content = iss_path.read_text(encoding="utf-8")
        match = re.search(r'#define\s+AppVersion\s+"([^"]+)"', content)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.group(1), config.APP_VERSION)
        self.assertIn("skipifnotsilent", content)
        self.assertIn("shellexec", content)
        self.assertIn("/RELAUNCH", content)
        self.assertIn("--restarted", content)


if __name__ == "__main__":
    unittest.main()
