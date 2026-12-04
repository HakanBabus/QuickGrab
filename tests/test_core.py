import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
import downloader


class TestPlatformDetection(unittest.TestCase):
    def test_major_platforms(self) -> None:
        cases = {
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "YouTube",
            "https://youtu.be/dQw4w9WgXcQ": "YouTube",
            "https://www.instagram.com/reel/ABC123/": "Instagram",
            "https://www.tiktok.com/@user/video/123456": "TikTok",
            "https://vm.tiktok.com/ZMj12345/": "TikTok",
            "https://x.com/user/status/123456": "X / Twitter",
            "https://www.reddit.com/r/python/comments/abc/": "Reddit",
            "https://kick.com/streamer": "Kick",
            "https://clips.twitch.tv/FunnyClip": "Twitch",
            "https://www.threads.net/@user/post/123": "Threads",
            "https://soundcloud.com/artist/track": "SoundCloud",
            "https://vimeo.com/123456": "Vimeo",
        }
        for url, expected in cases.items():
            self.assertEqual(config.detect_platform(url), expected)

    def test_invalid_or_unknown_urls(self) -> None:
        self.assertIsNone(config.detect_platform("not a url"))
        self.assertIsNone(config.detect_platform("https://example.com/video.mp4"))
        self.assertFalse(config.is_valid_url("ftp://example.com/file"))
        self.assertTrue(config.is_valid_url("https://example.com/watch?v=1"))

    def test_playlist_detection(self) -> None:
        self.assertTrue(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123"))
        self.assertTrue(config.is_playlist_url("https://www.youtube.com/playlist?list=PL123"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=RDabc"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc"))


class TestDownloaderHelpers(unittest.TestCase):
    def test_parse_time_to_seconds(self) -> None:
        self.assertIsNone(downloader.parse_time_to_seconds(""))
        self.assertEqual(downloader.parse_time_to_seconds("45"), 45.0)
        self.assertEqual(downloader.parse_time_to_seconds("01:30"), 90.0)
        self.assertEqual(downloader.parse_time_to_seconds("01:02:03"), 3723.0)
        with self.assertRaises(ValueError):
            downloader.parse_time_to_seconds("1:2:3:4")

    def test_parse_time_range(self) -> None:
        self.assertIsNone(downloader.parse_time_range("", ""))
        self.assertEqual(downloader.parse_time_range("00:10", "00:45"), (10.0, 45.0))
        with self.assertRaises(ValueError):
            downloader.parse_time_range("01:00", "00:30")

    def test_build_format_selector(self) -> None:
        self.assertEqual(downloader.build_format_selector("best", "mp3"), "bestaudio/best")
        self.assertIn("height<=1080", downloader.build_format_selector("1080", "mp4"))
        self.assertEqual(downloader.build_format_selector("best", "mkv"), "bv*+ba/best")

    def test_cookie_browsers_include_opera(self) -> None:
        keys = [k for k, _ in downloader.COOKIE_OPTIONS]
        for expected in ("none", "firefox", "edge", "chrome", "brave", "opera", "vivaldi"):
            self.assertIn(expected, keys)

    def test_find_ffmpeg_location_caching(self) -> None:
        with mock.patch.object(downloader.shutil, "which", return_value=r"C:\ffmpeg\bin\ffmpeg.exe") as mock_which:
            first = downloader.find_ffmpeg_location(force_refresh=True)
            second = downloader.find_ffmpeg_location()
            self.assertEqual(first, r"C:\ffmpeg\bin")
            self.assertEqual(second, r"C:\ffmpeg\bin")
            self.assertEqual(mock_which.call_count, 1)


class TestConfigAndHistory(unittest.TestCase):
    def test_config_atomic_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            dl_dir = str(Path(tmpdir) / "downloads")
            with mock.patch.object(config, "CONFIG_PATH", cfg_path):
                data = dict(config.DEFAULT_CONFIG, download_dir=dl_dir, default_quality="1080")
                config.save_config(data)
                self.assertTrue(cfg_path.exists())
                self.assertFalse(cfg_path.with_suffix(".json.tmp").exists())
                loaded = config.load_config()
                self.assertEqual(loaded["default_quality"], "1080")
                self.assertEqual(loaded["download_dir"], dl_dir)

    def test_history_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = Path(tmpdir) / "history.json"
            with mock.patch.object(config, "HISTORY_PATH", hist_path):
                self.assertEqual(config.load_history(), [])
                config.append_history({"title": "Test Video", "url": "https://youtu.be/1"})
                loaded = config.load_history()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0]["title"], "Test Video")
                config.clear_history()
                self.assertEqual(config.load_history(), [])


if __name__ == "__main__":
    unittest.main()
