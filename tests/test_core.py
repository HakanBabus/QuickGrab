import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config


class TestPlatformDetection(unittest.TestCase):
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
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                name, color = config.detect_platform_info(url)
                self.assertEqual(name, expected)
                self.assertTrue(color.startswith("#"))

    def test_invalid_or_unknown_urls(self) -> None:
        self.assertIsNone(config.detect_platform(""))
        self.assertIsNone(config.detect_platform("not a url"))
        self.assertIsNone(config.detect_platform("https://example.com/video.mp4"))
        self.assertFalse(config.is_valid_url("ftp://example.com/file"))
        self.assertFalse(config.is_valid_url("javascript:alert(1)"))
        self.assertTrue(config.is_valid_url("https://example.com/watch?v=1"))
        self.assertTrue(config.is_valid_url("  http://example.com/video  "))

    def test_playlist_detection(self) -> None:
        self.assertTrue(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123"))
        self.assertTrue(config.is_playlist_url("https://www.youtube.com/playlist?list=PL123"))
        self.assertTrue(config.is_playlist_url("https://soundcloud.com/artist/sets/my-album"))
        # YouTube auto-generated Mix/Radio URLs should NOT force playlist mode
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=RDabc"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc&list=RDMM123"))
        self.assertFalse(config.is_playlist_url("https://www.youtube.com/watch?v=abc"))
        self.assertFalse(config.is_playlist_url("not a url"))


class TestConfigAndHistory(unittest.TestCase):
    def test_config_atomic_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            dl_dir = str(Path(tmpdir) / "downloads")
            with mock.patch.object(config, "CONFIG_PATH", cfg_path):
                data = dict(config.DEFAULT_CONFIG, download_dir=dl_dir, default_quality="1080", auto_clipboard=True)
                config.save_config(data)
                self.assertTrue(cfg_path.exists())
                self.assertFalse(cfg_path.with_suffix(".json.tmp").exists())
                loaded = config.load_config()
                self.assertEqual(loaded["default_quality"], "1080")
                self.assertEqual(loaded["download_dir"], dl_dir)
                self.assertTrue(loaded["auto_clipboard"])

    def test_load_config_recovers_from_corrupt_json(self) -> None:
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

    def test_history_persistence_limit_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = Path(tmpdir) / "history.json"
            with mock.patch.object(config, "HISTORY_PATH", hist_path):
                self.assertEqual(config.load_history(), [])
                for i in range(5):
                    config.append_history({"title": f"Video {i}", "url": f"https://youtu.be/{i}"}, limit=3)
                loaded = config.load_history()
                self.assertEqual(len(loaded), 3)
                # Most recent entry should be first
                self.assertEqual(loaded[0]["title"], "Video 4")
                self.assertIn("timestamp", loaded[0])

                # Corrupt file recovery
                hist_path.write_text("not-json", encoding="utf-8")
                self.assertEqual(config.load_history(), [])

                config.clear_history()
                self.assertFalse(hist_path.exists())


if __name__ == "__main__":
    unittest.main()
