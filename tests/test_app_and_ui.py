import gc
import socket
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

import customtkinter as ctk
from PIL import Image

import app
import config
from core.models import TaskStatus, VideoInfo
import ui
from updater import UpdateInfo


class TestAppIconCliAndSingleInstance(unittest.TestCase):
    def test_create_app_icon_image(self) -> None:
        img = app.create_app_icon_image(128)
        self.assertEqual(img.size, (128, 128))
        self.assertEqual(img.mode, "RGBA")
        # Center pixel should be opaque white (download arrow shaft)
        center = img.getpixel((64, 54))
        self.assertGreater(center[3], 200)

    def test_ensure_icon_file_writes_ico(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ico_path = Path(tmpdir) / "app_icon.ico"
            with mock.patch.object(app, "ICON_PATH", ico_path):
                img = app.ensure_icon_file(force=True)
                self.assertEqual(img.size, (256, 256))
                self.assertTrue(ico_path.exists())
                self.assertGreater(ico_path.stat().st_size, 1000)

    def test_parse_cli_args(self) -> None:
        minimized, url, restarted = app._parse_cli_args(["--minimized", "https://youtu.be/dQw4w9WgXcQ"])
        self.assertTrue(minimized)
        self.assertEqual(url, "https://youtu.be/dQw4w9WgXcQ")
        self.assertFalse(restarted)

        minimized2, url2, restarted2 = app._parse_cli_args(["--restarted", "not-a-url"])
        self.assertFalse(minimized2)
        self.assertEqual(url2, "")
        self.assertTrue(restarted2)

    def test_single_instance_socket_signaling(self) -> None:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
        probe.close()

        with mock.patch.object(app, "SINGLE_INSTANCE_PORT", free_port):
            server_sock = app.try_signal_existing_instance()
            self.assertIsNotNone(server_sock)
            assert server_sock is not None
            try:
                second = app.try_signal_existing_instance()
                self.assertIsNone(second)
                server_sock.settimeout(2.0)
                conn, _ = server_sock.accept()
                with conn:
                    self.assertEqual(conn.recv(16), b"OPEN")
            finally:
                server_sock.close()


class TestDownloaderWindowUI(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = ctk.CTk()
            self.root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")

        self._tmpdir = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self._tmpdir.name) / "config.json"
        self.hist_path = Path(self._tmpdir.name) / "history.json"
        self.dl_dir = str(Path(self._tmpdir.name) / "downloads")
        self.cfg = dict(config.DEFAULT_CONFIG, download_dir=self.dl_dir)

        self._patches = [
            mock.patch.object(config, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(config, "HISTORY_PATH", self.hist_path),
            mock.patch.object(ui, "find_ffmpeg_location", return_value=r"C:\ffmpeg\bin"),
        ]
        for p in self._patches:
            p.start()

        self.win = ui.DownloaderWindow(
            master=self.root,
            config=self.cfg,
            show_on_init=False,
        )

    def tearDown(self) -> None:
        try:
            if self.win.winfo_exists():
                self.win.destroy()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        for p in reversed(self._patches):
            p.stop()
        self._tmpdir.cleanup()

    def test_set_url_fetches_info_and_enables_download(self) -> None:
        fake = VideoInfo(
            title="Awesome Demo Video",
            uploader="QuickGrab Channel",
            duration_text="4:20",
            duration_seconds=260.0,
            available_heights=[1080, 720, 480],
            thumbnail_url=None,
            filesize_approx=15_000_000,
            has_subtitles=True,
        )
        with mock.patch.object(ui, "fetch_video_info", return_value=fake):
            self.win.set_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            deadline = time.monotonic() + 2.5
            while not self.win._has_video_info and time.monotonic() < deadline:
                self.win._drain_callbacks()
                self.root.update()
                time.sleep(0.02)

            self.assertTrue(self.win._has_video_info)
            self.assertEqual(self.win.video_title_lbl.cget("text"), "Awesome Demo Video")
            self.assertIn("YouTube", self.win.platform_badge.cget("text"))
            self.assertEqual(self.win.download_btn.cget("state"), "normal")

            # Smart playlist auto-toggle resets when returning to a single video
            self.win.set_url("https://www.youtube.com/playlist?list=PL123")
            self.assertTrue(self.win.playlist_var.get())
            self.win._clear_url()
            self.assertFalse(self.win.playlist_var.get())
            self.assertFalse(self.win._has_video_info)
            self.assertEqual(self.win.download_btn.cget("state"), "disabled")

    def test_thumbnail_load_clear_and_reload_does_not_raise_tcl_error(self) -> None:
        thumb1 = Image.new("RGB", (176, 99), (255, 0, 0))
        thumb2 = Image.new("RGB", (176, 99), (0, 255, 0))
        info1 = VideoInfo(
            title="First Video",
            uploader="Channel A",
            duration_text="1:00",
            duration_seconds=60.0,
            available_heights=[1080, 720],
            thumbnail_url="https://example.com/thumb1.jpg",
        )
        info2 = VideoInfo(
            title="Second Video",
            uploader="Channel B",
            duration_text="2:00",
            duration_seconds=120.0,
            available_heights=[720, 480],
            thumbnail_url="https://example.com/thumb2.jpg",
        )

        def _drain_until(predicate, timeout: float = 2.5) -> None:
            deadline = time.monotonic() + timeout
            while not predicate() and time.monotonic() < deadline:
                self.win._drain_callbacks()
                self.root.update()
                time.sleep(0.02)

        with (
            mock.patch.object(ui, "fetch_video_info", side_effect=[info1, info2]),
            mock.patch.object(ui, "fetch_thumbnail_image", side_effect=[thumb1, thumb2]),
        ):
            self.win.set_url("https://www.youtube.com/watch?v=aaaaaaaaaaa")
            _drain_until(lambda: self.win._has_video_info and self.win._thumb_ctk_image is not None)
            self.assertTrue(self.win._has_video_info)
            self.assertFalse(self.win._is_fetching_info)
            self.assertIsNotNone(self.win._thumb_ctk_image)

            # Force GC and paste a second URL (previously raised TclError: image "pyimageN" doesn't exist)
            gc.collect()
            self.win.set_url("https://www.youtube.com/watch?v=bbbbbbbbbbb")
            _drain_until(lambda: self.win._has_video_info and self.win.video_title_lbl.cget("text") == "Second Video")
            _drain_until(lambda: self.win._thumb_ctk_image is not None)
            self.assertFalse(self.win._is_fetching_info)
            self.assertTrue(self.win._has_video_info)
            self.assertEqual(self.win.download_btn.cget("state"), "normal")

            # Clearing URL and forcing GC should not leave a dangling Tk image reference
            self.win._clear_url()
            gc.collect()
            self.win.thumb_lbl.configure(text="▶  Preview")
            self.assertFalse(self.win._is_fetching_info)
            self.assertIsNone(self.win._thumb_ctk_image)

    def test_start_download_blocks_duplicate_while_active(self) -> None:
        gate = threading.Event()
        started = threading.Event()

        def fake_download(**_kwargs):
            started.set()
            gate.wait(timeout=3.0)
            return str(Path(self.dl_dir) / "video.mp4"), "Video"

        self.win.manager._download_fn = fake_download
        self.win._has_video_info = True
        self.win._current_video_info = VideoInfo(
            title="Video",
            uploader="Ch",
            duration_text="1:00",
            duration_seconds=60.0,
            available_heights=[720],
        )
        self.win._suppress_url_trace = True
        self.win.url_var.set("https://www.youtube.com/watch?v=ccccccccccc")
        self.win._suppress_url_trace = False

        try:
            self.win._start_download()
            self.assertTrue(started.wait(timeout=2.0))
            self.assertEqual(len(self.win.manager.get_tasks()), 1)

            # Calling _start_download again while active must not spawn a duplicate task
            self.win._start_download()
            self.assertEqual(len(self.win.manager.get_tasks()), 1)
        finally:
            gate.set()

    def test_audio_format_disables_quality_and_subtitles(self) -> None:
        self.win.format_menu.set("Audio (MP3 - 320k)")
        self.win._on_format_selected("Audio (MP3 - 320k)")
        self.assertEqual(self.win.quality_menu.cget("state"), "disabled")
        self.assertEqual(self.win.subs_chk.cget("state"), "disabled")

        self.win.format_menu.set("Video (MP4)")
        self.win._on_format_selected("Video (MP4)")
        self.assertEqual(self.win.quality_menu.cget("state"), "normal")
        self.assertEqual(self.win.subs_chk.cget("state"), "normal")

    def test_queue_enqueue_and_clear_via_manager(self) -> None:
        self.win._enqueue_urls(
            [
                "https://youtu.be/one",
                "https://www.instagram.com/reel/two/",
            ]
        )
        tasks = self.win.manager.get_tasks()
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0].platform, "YouTube")
        self.assertEqual(tasks[1].platform, "Instagram")

        tasks[0].status = TaskStatus.COMPLETED
        self.win._clear_completed_queue()
        remaining = self.win.manager.get_tasks()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].platform, "Instagram")

    def test_update_banner_display(self) -> None:
        info = UpdateInfo(
            available=True,
            current_version="2.0.0",
            latest_version="2.1.0",
            release_url="https://github.com/HakanBabus/QuickGrab/releases/tag/v2.1.0",
            method="release",
            message="New version available: v2.1.0",
        )
        self.win.show_update_banner(info)
        self.assertIn("v2.1.0", self.win.update_banner_lbl.cget("text"))


if __name__ == "__main__":
    unittest.main()
