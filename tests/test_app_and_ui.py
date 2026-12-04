import socket
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

import customtkinter as ctk

import app
import config
from downloader import VideoInfo
import ui


class TestAppIconAndSingleInstance(unittest.TestCase):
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

    def test_single_instance_socket_signaling(self) -> None:
        # Pick an ephemeral free port for isolated testing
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
            available_heights=[1080, 720, 480],
            thumbnail_url=None,
        )
        with mock.patch.object(ui, "fetch_video_info", return_value=fake):
            self.win.set_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            deadline = time.monotonic() + 2.0
            while not self.win._has_video_info and time.monotonic() < deadline:
                self.win._drain_callbacks()
                self.root.update()
                time.sleep(0.02)

        self.assertTrue(self.win._has_video_info)
        self.assertEqual(self.win.video_title_lbl.cget("text"), "Awesome Demo Video")
        self.assertIn("YouTube", self.win.platform_badge.cget("text"))
        self.assertEqual(self.win.download_btn.cget("state"), "normal")

        # Clear resets state cleanly
        self.win._clear_url()
        self.assertFalse(self.win._has_video_info)
        self.assertEqual(self.win.download_btn.cget("state"), "disabled")

    def test_audio_format_disables_quality_and_subtitles(self) -> None:
        self.win.format_menu.set("Ses (MP3 - 320k)")
        self.win._on_format_selected("Ses (MP3 - 320k)")
        self.assertEqual(self.win.quality_menu.cget("state"), "disabled")
        self.assertEqual(self.win.subs_chk.cget("state"), "disabled")

        self.win.format_menu.set("Video (MP4)")
        self.win._on_format_selected("Video (MP4)")
        self.assertEqual(self.win.quality_menu.cget("state"), "normal")
        self.assertEqual(self.win.subs_chk.cget("state"), "normal")

    def test_queue_enqueue_and_clear(self) -> None:
        self.win._enqueue_urls(
            [
                "https://youtu.be/one",
                "https://www.instagram.com/reel/two/",
            ]
        )
        self.assertEqual(len(self.win._queue_items), 2)
        self.assertEqual(self.win._queue_items[0].platform, "YouTube")
        self.assertEqual(self.win._queue_items[1].platform, "Instagram")

        self.win._queue_items[0].status = "Tamamlandı"
        self.win._clear_completed_queue()
        self.assertEqual(len(self.win._queue_items), 1)
        self.assertEqual(self.win._queue_items[0].platform, "Instagram")


if __name__ == "__main__":
    unittest.main()
