import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image
import yt_dlp

import downloader


class TestTimeParsing(unittest.TestCase):
    def test_parse_time_to_seconds_valid(self) -> None:
        self.assertIsNone(downloader.parse_time_to_seconds(""))
        self.assertIsNone(downloader.parse_time_to_seconds("   "))
        self.assertEqual(downloader.parse_time_to_seconds("0"), 0.0)
        self.assertEqual(downloader.parse_time_to_seconds("45.5"), 45.5)
        self.assertEqual(downloader.parse_time_to_seconds("01:30"), 90.0)
        self.assertEqual(downloader.parse_time_to_seconds("01:02:03"), 3723.0)

    def test_parse_time_to_seconds_invalid(self) -> None:
        for bad in ("abc", "1:2:3:4", "-10", "01:xx", "1::2"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    downloader.parse_time_to_seconds(bad)

    def test_parse_time_range(self) -> None:
        self.assertIsNone(downloader.parse_time_range("", ""))
        self.assertEqual(downloader.parse_time_range("00:10", "00:45"), (10.0, 45.0))
        self.assertEqual(downloader.parse_time_range("00:15", ""), (15.0, float("inf")))
        self.assertEqual(downloader.parse_time_range("", "00:30"), (0.0, 30.0))
        with self.assertRaises(ValueError):
            downloader.parse_time_range("01:00", "00:30")
        with self.assertRaises(ValueError):
            downloader.parse_time_range("00:30", "00:30")


class TestFormatAndOptions(unittest.TestCase):
    def test_build_format_selector_matrix(self) -> None:
        for audio_fmt in ("mp3", "m4a", "wav"):
            self.assertEqual(downloader.build_format_selector("best", audio_fmt), "bestaudio/best")
            self.assertEqual(downloader.build_format_selector("1080", audio_fmt), "bestaudio/best")

        self.assertIn("ext=mp4", downloader.build_format_selector("best", "mp4"))
        self.assertEqual(downloader.build_format_selector("best", "mkv"), "bv*+ba/best")
        self.assertEqual(downloader.build_format_selector("best", "webm"), "bv*+ba/best")
        self.assertIn("height<=1080", downloader.build_format_selector("1080", "mp4"))
        self.assertIn("height<=720", downloader.build_format_selector("720", "mkv"))

    def test_cookie_browsers_complete(self) -> None:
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

    def test_build_common_opts(self) -> None:
        with mock.patch.object(downloader, "find_ffmpeg_location", return_value=r"C:\ffmpeg\bin"):
            opts = downloader._build_common_opts(cookie_browser="firefox", playlist_mode=True)
            self.assertFalse(opts["noplaylist"])
            self.assertEqual(opts["socket_timeout"], 15)
            self.assertEqual(opts["ffmpeg_location"], r"C:\ffmpeg\bin")
            self.assertEqual(opts["cookiesfrombrowser"], ("firefox",))


class TestMetadataAndDownloads(unittest.TestCase):
    def test_fetch_video_info_single_video(self) -> None:
        fake_info = {
            "title": "Sample Video",
            "uploader": "Sample Channel",
            "duration": 185,
            "thumbnail": "https://img.example.com/thumb.jpg",
            "extractor_key": "Youtube",
            "formats": [
                {"height": 720, "vcodec": "avc1"},
                {"height": 1080, "vcodec": "avc1"},
                {"height": 1080, "vcodec": "none"},
                {"height": 2160, "vcodec": "vp9"},
            ],
        }
        fake_ydl = mock.MagicMock()
        fake_ydl.__enter__.return_value.extract_info.return_value = fake_info

        with mock.patch.object(yt_dlp, "YoutubeDL", return_value=fake_ydl):
            info = downloader.fetch_video_info("https://youtu.be/abc")

        self.assertEqual(info.title, "Sample Video")
        self.assertEqual(info.uploader, "Sample Channel")
        self.assertEqual(info.duration_text, "3:05")
        self.assertEqual(info.available_heights, [2160, 1080, 720])
        self.assertFalse(info.is_playlist)

    def test_fetch_video_info_playlist_capped(self) -> None:
        entries_gen = ({"title": f"Item {i}", "thumbnail": "https://img.example.com/p.jpg"} for i in range(120))
        fake_info = {
            "title": "Big Playlist",
            "channel": "Creator",
            "playlist_count": 120,
            "entries": entries_gen,
            "extractor_key": "YoutubeTab",
        }
        fake_ydl = mock.MagicMock()
        fake_ydl.__enter__.return_value.extract_info.return_value = fake_info

        with mock.patch.object(yt_dlp, "YoutubeDL", return_value=fake_ydl):
            info = downloader.fetch_video_info("https://youtube.com/playlist?list=PL1", playlist_mode=True)

        self.assertTrue(info.is_playlist)
        self.assertEqual(info.playlist_count, 120)
        self.assertEqual(info.duration_text, "120 video")

    def test_fetch_video_info_empty_raises(self) -> None:
        fake_ydl = mock.MagicMock()
        fake_ydl.__enter__.return_value.extract_info.return_value = None
        with mock.patch.object(yt_dlp, "YoutubeDL", return_value=fake_ydl):
            with self.assertRaises(ValueError):
                downloader.fetch_video_info("https://youtu.be/empty")

    def test_fetch_thumbnail_image(self) -> None:
        buf = io.BytesIO()
        Image.new("RGB", (320, 180), (40, 120, 220)).save(buf, format="PNG")
        raw_png = buf.getvalue()

        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value.read.return_value = raw_png

        with mock.patch.object(downloader.urllib.request, "urlopen", return_value=fake_resp):
            img = downloader.fetch_thumbnail_image("https://img.example.com/t.png", size=(176, 99))

        self.assertIsNotNone(img)
        assert img is not None
        self.assertEqual(img.size, (176, 99))

    def test_download_video_progress_and_audio_postprocessor(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "Track [id1].mp3"
            out_file.write_bytes(b"fake-mp3")

            captured_opts: dict = {}
            progress_events: list[tuple[float, str]] = []

            def fake_ydl_ctor(opts: dict):
                captured_opts.update(opts)
                inst = mock.MagicMock()

                def fake_extract(url: str, download: bool = True):
                    hook = opts["progress_hooks"][0]
                    hook(
                        {
                            "status": "downloading",
                            "downloaded_bytes": 500,
                            "total_bytes": 1000,
                            "_speed_str": "2.0MiB/s",
                            "_eta_str": "00:05",
                            "info_dict": {},
                        }
                    )
                    hook({"status": "finished", "filename": str(out_file)})
                    return {"title": "Track"}

                inst.__enter__.return_value.extract_info.side_effect = fake_extract
                inst.__enter__.return_value.prepare_filename.return_value = str(Path(tmpdir) / "Track [id1].webm")
                return inst

            with mock.patch.object(yt_dlp, "YoutubeDL", side_effect=fake_ydl_ctor):
                saved, title = downloader.download_video(
                    url="https://youtu.be/id1",
                    download_dir=tmpdir,
                    container="mp3",
                    trim_start="00:05",
                    trim_end="00:20",
                    on_progress=lambda p, m: progress_events.append((p, m)),
                )

            self.assertEqual(title, "Track")
            self.assertEqual(saved, str(out_file))
            self.assertEqual(captured_opts["postprocessors"][0]["preferredcodec"], "mp3")
            self.assertIn("download_ranges", captured_opts)
            self.assertGreaterEqual(len(progress_events), 2)
            self.assertAlmostEqual(progress_events[0][0], 0.5)

    def test_download_video_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            def fake_ydl_ctor(opts: dict):
                inst = mock.MagicMock()

                def fake_extract(url: str, download: bool = True):
                    opts["progress_hooks"][0]({"status": "downloading", "downloaded_bytes": 10, "total_bytes": 100})

                inst.__enter__.return_value.extract_info.side_effect = fake_extract
                return inst

            with mock.patch.object(yt_dlp, "YoutubeDL", side_effect=fake_ydl_ctor):
                with self.assertRaises(yt_dlp.utils.DownloadCancelled):
                    downloader.download_video(
                        url="https://youtu.be/cancel",
                        download_dir=tmpdir,
                        cancel_check=lambda: True,
                    )

    def test_update_yt_dlp_success_and_failure(self) -> None:
        ok_proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="ok", stderr="")
        with mock.patch.object(downloader.subprocess, "run", return_value=ok_proc):
            ok, msg = downloader.update_yt_dlp()
            self.assertTrue(ok)
            self.assertIn("güncellendi", msg.lower())

        fail_proc = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="network error")
        with mock.patch.object(downloader.subprocess, "run", return_value=fail_proc):
            ok, msg = downloader.update_yt_dlp()
            self.assertFalse(ok)
            self.assertIn("network error", msg)


if __name__ == "__main__":
    unittest.main()
