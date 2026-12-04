import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

APP_NAME = "QuickGrab"
APP_VERSION = "1.3.0"
GITHUB_REPO = "HakanBabus/QuickGrab"

IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent

if IS_FROZEN:
    _local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    DATA_DIR = _local_app_data / APP_NAME
    DATA_DIR.mkdir(parents=True, exist_ok=True)
else:
    DATA_DIR = APP_DIR

CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_PATH = DATA_DIR / "history.json"
LOG_PATH = DATA_DIR / "quickgrab.log"
ICON_PATH = (APP_DIR / "app_icon.ico") if (APP_DIR / "app_icon.ico").exists() else (DATA_DIR / "app_icon.ico")

DEFAULT_DOWNLOAD_DIR = str(Path.home() / "Downloads" / "VideoDownloader")

DEFAULT_CONFIG: dict[str, Any] = {
    "download_dir": DEFAULT_DOWNLOAD_DIR,
    "default_quality": "best",
    "default_format": "mp4",
    "auto_clipboard": False,
    "cookie_browser": "none",
    "download_subtitles": False,
    "subtitle_langs": "tr,en",
    "playlist_mode": False,
    "filename_template": "title_id",
}

FILENAME_TEMPLATES: dict[str, tuple[str, str]] = {
    "title_id": ("Başlık [ID]", "%(title).120B [%(id)s].%(ext)s"),
    "uploader_title": ("Kanal - Başlık [ID]", "%(uploader).40B - %(title).100B [%(id)s].%(ext)s"),
    "title_only": ("Sadece Başlık", "%(title).140B.%(ext)s"),
}


def _host_pattern(*domains: str) -> re.Pattern[str]:
    joined = "|".join(re.escape(d) for d in domains)
    return re.compile(rf"^(?:[^.]+\.)*(?:{joined})$", re.IGNORECASE)


SUPPORTED_PLATFORMS: list[tuple[str, re.Pattern[str], str]] = [
    ("YouTube", _host_pattern("youtube.com", "youtu.be", "youtube-nocookie.com"), "#FF3B30"),
    ("Instagram", _host_pattern("instagram.com", "instagr.am"), "#E1306C"),
    ("TikTok", _host_pattern("tiktok.com"), "#00B8C4"),
    ("X / Twitter", _host_pattern("twitter.com", "x.com", "t.co"), "#1DA1F2"),
    ("Reddit", _host_pattern("reddit.com", "redd.it", "v.redd.it"), "#FF4500"),
    ("Facebook", _host_pattern("facebook.com", "fb.watch", "fb.com"), "#1877F2"),
    ("Twitch", _host_pattern("twitch.tv"), "#9146FF"),
    ("Kick", _host_pattern("kick.com"), "#22C55E"),
    ("Threads", _host_pattern("threads.net", "threads.com"), "#4B5563"),
    ("Pinterest", _host_pattern("pinterest.com", "pin.it"), "#E60023"),
    ("Vimeo", _host_pattern("vimeo.com"), "#1AB7EA"),
    ("Dailymotion", _host_pattern("dailymotion.com", "dai.ly"), "#0066DC"),
    ("LinkedIn", _host_pattern("linkedin.com"), "#0A66C2"),
    ("Snapchat", _host_pattern("snapchat.com"), "#CA8A04"),
    ("SoundCloud", _host_pattern("soundcloud.com"), "#FF5500"),
    ("Bandcamp", _host_pattern("bandcamp.com"), "#1DA0C3"),
    ("Bilibili", _host_pattern("bilibili.com", "b23.tv"), "#00A1D6"),
    ("Streamable", _host_pattern("streamable.com"), "#0F90FA"),
    ("Loom", _host_pattern("loom.com"), "#625DF5"),
    ("VK", _host_pattern("vk.com", "vkvideo.ru"), "#0077FF"),
]


def load_config() -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                config.update(data)
        except (OSError, json.JSONDecodeError):
            pass

    os.makedirs(config["download_dir"], exist_ok=True)
    return config


def _write_json_atomic(path: Path, data: Any) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def save_config(config: dict[str, Any]) -> None:
    os.makedirs(config.get("download_dir", DEFAULT_DOWNLOAD_DIR), exist_ok=True)
    _write_json_atomic(CONFIG_PATH, config)


def detect_platform_info(url: str) -> tuple[str | None, str]:
    if not is_valid_url(url):
        return None, "#2B2D30"
    host = (urlparse(url.strip()).hostname or "").lower()
    if not host:
        return None, "#2B2D30"
    for name, pattern, color in SUPPORTED_PLATFORMS:
        if pattern.match(host):
            return name, color
    return None, "#3B82F6"


def detect_platform(url: str) -> str | None:
    name, _ = detect_platform_info(url)
    return name


def is_valid_url(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    return bool(re.match(r"^https?://[^\s/$.?#].[^\s]*$", url.strip(), re.IGNORECASE))


def is_playlist_url(url: str) -> bool:
    if not is_valid_url(url):
        return False
    cleaned = url.strip()
    if re.search(r"[?&]list=RD", cleaned, re.IGNORECASE):
        return False
    return bool(re.search(r"([?&]list=|/playlist\b|/sets/)", cleaned, re.IGNORECASE))


def load_history() -> list[dict[str, Any]]:
    if not HISTORY_PATH.exists():
        return []
    try:
        with HISTORY_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def append_history(entry: dict[str, Any], limit: int = 100) -> None:
    history = load_history()
    item = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        **entry,
    }
    history.insert(0, item)
    history = history[:limit]
    try:
        _write_json_atomic(HISTORY_PATH, history)
    except OSError:
        pass


def clear_history() -> None:
    if HISTORY_PATH.exists():
        try:
            HISTORY_PATH.unlink()
        except OSError:
            pass
