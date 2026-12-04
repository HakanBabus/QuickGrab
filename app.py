import ctypes
import ctypes.wintypes
import logging
from logging.handlers import RotatingFileHandler
import os
import queue
import socket
import sys
import threading
import time
from typing import Any

import customtkinter as ctk
import pyperclip
import pystray
from PIL import Image, ImageDraw

from config import APP_DIR, APP_VERSION, ICON_PATH, LOG_PATH, detect_platform, load_config, save_config
from downloader import update_yt_dlp
from ui import DownloaderWindow
from updater import apply_update, check_for_updates, spawn_restarted_app

_log_handler = RotatingFileHandler(
    str(LOG_PATH),
    maxBytes=1_000_000,
    backupCount=2,
    encoding="utf-8",
)
logging.basicConfig(
    handlers=[_log_handler],
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

SINGLE_INSTANCE_PORT = 57432
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_D = 0x44
HOTKEY_ID_CTRL_ALT = 1
HOTKEY_ID_ALT_SHIFT = 2


def create_app_icon_image(size: int = 256) -> Image.Image:
    """Render a crisp, supersampled gradient squircle download icon."""
    hi = max(512, size * 2)
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))

    # Diagonal vibrant indigo -> royal blue -> cyan gradient background
    grad = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    px = grad.load()
    c1 = (79, 70, 229)    # #4F46E5 Indigo
    c2 = (37, 99, 235)    # #2563EB Royal Blue
    c3 = (6, 182, 212)    # #06B6D4 Cyan
    denom = float(2 * (hi - 1))
    for y in range(hi):
        for x in range(hi):
            t = (x + y) / denom
            if t < 0.5:
                u = t * 2.0
                r = int(c1[0] + (c2[0] - c1[0]) * u)
                g = int(c1[1] + (c2[1] - c1[1]) * u)
                b = int(c1[2] + (c2[2] - c1[2]) * u)
            else:
                u = (t - 0.5) * 2.0
                r = int(c2[0] + (c3[0] - c2[0]) * u)
                g = int(c2[1] + (c3[1] - c2[1]) * u)
                b = int(c2[2] + (c3[2] - c2[2]) * u)
            px[x, y] = (r, g, b, 255)

    margin = int(hi * 0.055)
    radius = int(hi * 0.24)
    mask = Image.new("L", (hi, hi), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(
        [margin, margin, hi - margin, hi - margin],
        radius=radius,
        fill=255,
    )
    img.paste(grad, (0, 0), mask)

    # Subtle top glass sheen + crisp inner highlight border
    overlay = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    ov_draw.ellipse(
        [-int(hi * 0.15), -int(hi * 0.35), int(hi * 1.15), int(hi * 0.52)],
        fill=(255, 255, 255, 34),
    )
    ov_draw.rounded_rectangle(
        [margin + 4, margin + 4, hi - margin - 4, hi - margin - 4],
        radius=max(1, radius - 4),
        outline=(255, 255, 255, 55),
        width=max(2, int(hi * 0.012)),
    )
    img = Image.alpha_composite(img, Image.composite(overlay, Image.new("RGBA", (hi, hi), (0, 0, 0, 0)), mask))

    # Crisp white download glyph with subtle drop shadow
    cx = hi // 2
    stroke = max(4, int(hi * 0.095))
    shaft_top = int(hi * 0.22)
    shaft_bot = int(hi * 0.58)
    head_half = int(hi * 0.19)
    head_y = int(hi * 0.45)
    tip_y = int(hi * 0.64)

    tray_left = int(hi * 0.23)
    tray_right = int(hi * 0.77)
    tray_top = int(hi * 0.62)
    tray_bot = int(hi * 0.77)

    def _draw_glyph(layer: ImageDraw.ImageDraw, dx: int, dy: int, color: tuple[int, int, int, int]) -> None:
        # Vertical shaft with rounded ends
        layer.line([(cx + dx, shaft_top + dy), (cx + dx, shaft_bot + dy)], fill=color, width=stroke)
        r_cap = stroke // 2
        layer.ellipse([cx + dx - r_cap, shaft_top + dy - r_cap, cx + dx + r_cap, shaft_top + dy + r_cap], fill=color)
        # Chevron arrow head
        layer.line([(cx - head_half + dx, head_y + dy), (cx + dx, tip_y + dy)], fill=color, width=stroke)
        layer.line([(cx + head_half + dx, head_y + dy), (cx + dx, tip_y + dy)], fill=color, width=stroke)
        for px_c, py_c in (
            (cx - head_half + dx, head_y + dy),
            (cx + head_half + dx, head_y + dy),
            (cx + dx, tip_y + dy),
        ):
            layer.ellipse([px_c - r_cap, py_c - r_cap, px_c + r_cap, py_c + r_cap], fill=color)
        # Dock tray bracket (U-shape with rounded corners)
        layer.line([(tray_left + dx, tray_top + dy), (tray_left + dx, tray_bot + dy)], fill=color, width=stroke)
        layer.line([(tray_left + dx, tray_bot + dy), (tray_right + dx, tray_bot + dy)], fill=color, width=stroke)
        layer.line([(tray_right + dx, tray_top + dy), (tray_right + dx, tray_bot + dy)], fill=color, width=stroke)
        for px_c, py_c in (
            (tray_left + dx, tray_top + dy),
            (tray_left + dx, tray_bot + dy),
            (tray_right + dx, tray_bot + dy),
            (tray_right + dx, tray_top + dy),
        ):
            layer.ellipse([px_c - r_cap, py_c - r_cap, px_c + r_cap, py_c + r_cap], fill=color)

    glyph_layer = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glyph_layer)
    shadow_off = max(2, int(hi * 0.02))
    _draw_glyph(g_draw, 0, shadow_off, (15, 23, 42, 75))
    _draw_glyph(g_draw, 0, 0, (255, 255, 255, 255))
    img = Image.alpha_composite(img, glyph_layer)

    if hi != size:
        img = img.resize((size, size), Image.Resampling.LANCZOS)
    return img


def ensure_icon_file(force: bool = False) -> Image.Image:
    img = create_app_icon_image(256)
    if force or not ICON_PATH.exists():
        try:
            img.save(
                ICON_PATH,
                format="ICO",
                sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
            )
        except Exception:
            pass
    return img


def try_signal_existing_instance() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        sock.listen(5)
        return sock
    except OSError:
        sock.close()
        try:
            client = socket.create_connection(("127.0.0.1", SINGLE_INSTANCE_PORT), timeout=1.5)
            client.sendall(b"OPEN")
            client.close()
        except OSError:
            pass
        return None


class QuickGrabApp:
    def __init__(self, instance_sock: socket.socket, start_minimized: bool = False) -> None:
        self.instance_sock = instance_sock
        self.start_minimized = start_minimized
        self.config: dict[str, Any] = load_config()
        self.icon_image = ensure_icon_file()
        self.popup: DownloaderWindow | None = None
        self.stop_event = threading.Event()
        self.ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._hotkey_thread_id: int | None = None
        self._last_open_ts: float = 0.0

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.root = ctk.CTk()
        self.root.withdraw()
        if ICON_PATH.exists():
            try:
                self.root.iconbitmap(str(ICON_PATH))
                self.root.after(250, lambda: self.root.iconbitmap(str(ICON_PATH)))
            except Exception:
                pass

        self.tray_icon = pystray.Icon(
            "QuickGrab",
            self.icon_image,
            f"QuickGrab v{APP_VERSION} (Ctrl+Alt+D / Alt+Shift+D)",
            menu=self._build_tray_menu(),
        )

    def _build_tray_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(
                "İndirme Penceresini Aç (Ctrl+Alt+D)",
                lambda _icon, _item: self.ui_queue.put(("open", "")),
                default=True,
            ),
            pystray.MenuItem(
                "Otomatik Pano İzleme",
                self._toggle_auto_clipboard,
                checked=lambda _item: bool(self.config.get("auto_clipboard", False)),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "İndirilenler Klasörünü Aç",
                lambda _icon, _item: self._open_folder(),
            ),
            pystray.MenuItem(
                "yt-dlp Güncelle",
                lambda _icon, _item: threading.Thread(target=self._run_update, daemon=True).start(),
            ),
            pystray.MenuItem(
                "QuickGrab Güncelle",
                lambda _icon, _item: threading.Thread(target=self._run_app_update, daemon=True).start(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Çıkış",
                lambda _icon, _item: self.ui_queue.put(("shutdown", None)),
            ),
        )

    def _poll_ui_queue(self) -> None:
        while not self.ui_queue.empty():
            try:
                action, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            if action == "open":
                self.open_popup(payload or "")
            elif action == "sync_config":
                if self.popup is not None and self.popup.winfo_exists():
                    self.popup.sync_from_config()
            elif action == "shutdown":
                self.shutdown()
                return
            elif action == "restart":
                self.restart()
                return
        if not self.stop_event.is_set():
            self.root.after(100, self._poll_ui_queue)

    def notify(self, title: str, message: str) -> None:
        try:
            self.tray_icon.notify(message, title)
        except Exception:
            pass

    def _prewarm_popup(self) -> None:
        if self.stop_event.is_set() or (self.popup is not None and self.popup.winfo_exists()):
            return
        try:
            self.popup = DownloaderWindow(
                master=self.root,
                config=self.config,
                initial_url="",
                on_notify=self.notify,
                on_config_changed=self._on_ui_config_changed,
                on_close_callback=self._on_popup_closed,
                on_request_restart=lambda: self.ui_queue.put(("restart", None)),
                show_on_init=False,
                icon_image=self.icon_image,
            )
            logging.info("Pre-warmed DownloaderWindow in background")
        except Exception:
            logging.exception("Failed to pre-warm DownloaderWindow")

    def open_popup(self, initial_url: str = "") -> None:
        now = time.monotonic()
        if not initial_url and (now - self._last_open_ts) < 0.25:
            return
        self._last_open_ts = now
        logging.info("open_popup called (initial_url=%r)", initial_url)
        try:
            if self.popup is not None and self.popup.winfo_exists():
                self.popup.present(initial_url=initial_url)
                return

            self.popup = DownloaderWindow(
                master=self.root,
                config=self.config,
                initial_url=initial_url,
                on_notify=self.notify,
                on_config_changed=self._on_ui_config_changed,
                on_close_callback=self._on_popup_closed,
                on_request_restart=lambda: self.ui_queue.put(("restart", None)),
                show_on_init=True,
                icon_image=self.icon_image,
            )
        except Exception:
            logging.exception("Failed to open DownloaderWindow")

    def _on_ui_config_changed(self) -> None:
        self.tray_icon.update_menu()

    def _on_popup_closed(self) -> None:
        self.popup = None

    def _toggle_auto_clipboard(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        new_val = not bool(self.config.get("auto_clipboard", False))
        self.config["auto_clipboard"] = new_val
        save_config(self.config)
        self.tray_icon.update_menu()
        if self.popup is not None and self.popup.winfo_exists():
            self.ui_queue.put(("sync_config", None))
        state_text = "açıldı" if new_val else "kapatıldı"
        self.notify("Otomatik Pano İzleme", f"Pano izleme {state_text}.")

    def _open_folder(self) -> None:
        os.makedirs(self.config["download_dir"], exist_ok=True)
        os.startfile(self.config["download_dir"])

    def _run_update(self) -> None:
        self.notify("QuickGrab", "yt-dlp güncelleniyor...")
        ok, msg = update_yt_dlp()
        self.notify("yt-dlp Güncelleme" if ok else "Güncelleme Hatası", msg)

    def _run_app_update(self) -> None:
        self.notify("QuickGrab", "Uygulama güncellemeleri kontrol ediliyor...")
        ok, msg, needs_restart = apply_update()
        self.notify("QuickGrab Güncelleme" if ok else "Güncelleme Hatası", msg)
        if ok and needs_restart:
            self.ui_queue.put(("restart", None))

    def _startup_update_check(self) -> None:
        time.sleep(5.0)
        if self.stop_event.is_set():
            return
        try:
            info = check_for_updates()
            if info.available:
                self.notify("QuickGrab Güncellemesi Mevcut", info.message)
        except Exception:
            pass

    def _hotkey_listener(self) -> None:
        user32 = ctypes.windll.user32
        self._hotkey_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        reg1 = user32.RegisterHotKey(None, HOTKEY_ID_CTRL_ALT, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_D)
        reg2 = user32.RegisterHotKey(None, HOTKEY_ID_ALT_SHIFT, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, VK_D)
        logging.info("Hotkeys registered: Ctrl+Alt+D=%s, Alt+Shift+D=%s", bool(reg1), bool(reg2))
        if not reg1 and not reg2:
            return
        try:
            msg = ctypes.wintypes.MSG()
            while not self.stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY and msg.wParam in (HOTKEY_ID_CTRL_ALT, HOTKEY_ID_ALT_SHIFT):
                    logging.info("Hotkey triggered (id=%s)", msg.wParam)
                    self.ui_queue.put(("open", ""))
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            logging.exception("Hotkey listener error")
        finally:
            if reg1:
                user32.UnregisterHotKey(None, HOTKEY_ID_CTRL_ALT)
            if reg2:
                user32.UnregisterHotKey(None, HOTKEY_ID_ALT_SHIFT)

    def _instance_listener(self) -> None:
        self.instance_sock.settimeout(1.0)
        while not self.stop_event.is_set():
            try:
                conn, _ = self.instance_sock.accept()
                with conn:
                    data = conn.recv(64)
                    logging.info("Instance listener received: %r", data)
                    if data == b"OPEN":
                        self.ui_queue.put(("open", ""))
            except socket.timeout:
                continue
            except OSError:
                break

    def _clipboard_watcher(self) -> None:
        try:
            last_clip = (pyperclip.paste() or "").strip()
        except Exception:
            last_clip = ""

        while not self.stop_event.is_set():
            time.sleep(0.8)
            if not self.config.get("auto_clipboard", False):
                continue
            try:
                current = (pyperclip.paste() or "").strip()
            except Exception:
                continue

            if current and current != last_clip:
                last_clip = current
                if detect_platform(current):
                    self.ui_queue.put(("open", current))

    def run(self) -> None:
        self.tray_icon.run_detached()

        threading.Thread(target=self._hotkey_listener, daemon=True).start()
        threading.Thread(target=self._instance_listener, daemon=True).start()
        threading.Thread(target=self._clipboard_watcher, daemon=True).start()
        threading.Thread(target=self._startup_update_check, daemon=True).start()

        self.root.after(100, self._poll_ui_queue)
        if self.start_minimized:
            self.root.after(150, self._prewarm_popup)
            self.notify(f"QuickGrab v{APP_VERSION} Hazır", "Ctrl+Alt+D veya Alt+Shift+D ile açabilirsiniz.")
        else:
            self.root.after(50, lambda: self.open_popup(""))
        self.root.mainloop()

    def restart(self) -> None:
        self.shutdown()
        try:
            spawn_restarted_app()
        except Exception:
            logging.exception("Failed to restart QuickGrab")

    def shutdown(self) -> None:
        self.stop_event.set()
        if self._hotkey_thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_thread_id, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        try:
            self.instance_sock.close()
        except OSError:
            pass
        try:
            self.tray_icon.stop()
        except Exception:
            pass
        self.root.quit()


def _set_windows_app_id() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("QuickGrab")
    except Exception:
        pass


def main() -> None:
    _set_windows_app_id()
    start_minimized = any(arg in ("--minimized", "--background") for arg in sys.argv[1:])
    sock = try_signal_existing_instance()
    if sock is None:
        logging.info("Signaled existing instance to open.")
        sys.exit(0)
    try:
        app = QuickGrabApp(sock, start_minimized=start_minimized)
        app.run()
    except Exception:
        logging.exception("Fatal error in QuickGrabApp")
        raise


if __name__ == "__main__":
    main()
