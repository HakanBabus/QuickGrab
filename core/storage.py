from __future__ import annotations

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
from typing import Any, TypeVar
import uuid

from core.models import DownloadTask
from core.validators import parse_rate_limit, validate_proxy_url, validate_subtitle_langs

T = TypeVar("T")

_CONFIG_LOCK = threading.RLock()
_HISTORY_LOCK = threading.RLock()
_QUEUE_LOCK = threading.RLock()

VALID_QUALITIES = {"best", "2160", "1440", "1080", "720", "480", "360"}
VALID_FORMATS = {"mp4", "mkv", "webm", "mp3", "m4a", "wav"}
VALID_COOKIE_BROWSERS = {"none", "firefox", "edge", "chrome", "brave", "opera", "vivaldi"}
VALID_FILENAME_TEMPLATES = {"title_id", "uploader_title", "title_only"}


def write_json_atomic(path: Path, data: Any) -> None:
    """Atomically write JSON via a unique temporary file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            json.dump(data, tmp, indent=2, ensure_ascii=False)
            tmp.flush()
            try:
                os.fsync(tmp.fileno())
            except OSError:
                pass

        last_err: OSError | None = None
        for attempt in range(4):
            try:
                os.replace(tmp_path, path)
                tmp_path = None
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.03 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def read_json_safe(path: Path, default: T, backup_corrupt: bool = True) -> T:
    """Read JSON from disk; back up corrupt files instead of crashing."""
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        logging.warning("Corrupt JSON detected at %s; falling back to defaults.", path)
        if backup_corrupt:
            try:
                corrupt_backup = path.with_suffix(path.suffix + ".corrupt")
                shutil.copy2(path, corrupt_backup)
            except OSError:
                pass
        return default
    except OSError as exc:
        logging.warning("Failed to read %s: %s", path, exc)
        return default


def sanitize_config(raw: dict[str, Any] | None, defaults: dict[str, Any]) -> dict[str, Any]:
    """Validate and coerce configuration fields safely against defaults."""
    cfg = dict(defaults)
    if isinstance(raw, dict):
        cfg.update(raw)

    # Validate enums
    if cfg.get("default_quality") not in VALID_QUALITIES:
        cfg["default_quality"] = defaults["default_quality"]
    if cfg.get("default_format") not in VALID_FORMATS:
        cfg["default_format"] = defaults["default_format"]
    if cfg.get("cookie_browser") not in VALID_COOKIE_BROWSERS:
        cfg["cookie_browser"] = defaults["cookie_browser"]
    if cfg.get("filename_template") not in VALID_FILENAME_TEMPLATES:
        cfg["filename_template"] = defaults["filename_template"]

    # Validate booleans
    for bool_key in (
        "auto_clipboard",
        "download_subtitles",
        "playlist_mode",
        "embed_metadata",
        "embed_thumbnail",
        "minimize_to_tray",
        "auto_check_updates",
    ):
        cfg[bool_key] = bool(cfg.get(bool_key, defaults.get(bool_key, False)))

    # Validate integers with bounds
    try:
        cfg["max_concurrent_downloads"] = max(1, min(3, int(cfg.get("max_concurrent_downloads", 2))))
    except (TypeError, ValueError):
        cfg["max_concurrent_downloads"] = int(defaults.get("max_concurrent_downloads", 2))

    try:
        cfg["concurrent_fragments"] = max(1, min(8, int(cfg.get("concurrent_fragments", 4))))
    except (TypeError, ValueError):
        cfg["concurrent_fragments"] = int(defaults.get("concurrent_fragments", 4))

    # Validate subtitle languages
    langs = validate_subtitle_langs(str(cfg.get("subtitle_langs") or ""))
    cfg["subtitle_langs"] = ",".join(langs)

    # Validate rate limit
    raw_limit = str(cfg.get("rate_limit") or "").strip()
    try:
        parse_rate_limit(raw_limit)
        cfg["rate_limit"] = raw_limit
    except ValueError:
        cfg["rate_limit"] = ""

    # Validate proxy URL
    raw_proxy = str(cfg.get("proxy_url") or "").strip()
    try:
        cfg["proxy_url"] = validate_proxy_url(raw_proxy)
    except ValueError:
        cfg["proxy_url"] = ""

    # Validate download_dir with safe fallback if drive/path is unavailable
    dl_dir = str(cfg.get("download_dir") or "").strip() or str(defaults["download_dir"])
    try:
        os.makedirs(dl_dir, exist_ok=True)
        cfg["download_dir"] = dl_dir
    except OSError as exc:
        fallback = str(defaults["download_dir"])
        logging.warning("Download dir '%s' unavailable (%s); falling back to '%s'.", dl_dir, exc, fallback)
        try:
            os.makedirs(fallback, exist_ok=True)
        except OSError:
            pass
        cfg["download_dir"] = fallback

    cfg["schema_version"] = int(defaults.get("schema_version", 2))
    return cfg


def load_config_file(config_path: Path, defaults: dict[str, Any]) -> dict[str, Any]:
    with _CONFIG_LOCK:
        raw = read_json_safe(config_path, default={})
        if not isinstance(raw, dict):
            raw = {}
        return sanitize_config(raw, defaults)


def save_config_file(config_path: Path, config: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    with _CONFIG_LOCK:
        sanitized = sanitize_config(config, defaults)
        config.clear()
        config.update(sanitized)
        try:
            write_json_atomic(config_path, sanitized)
        except OSError as exc:
            logging.error("Failed to save config to %s: %s", config_path, exc)
        return sanitized


def load_history_file(history_path: Path) -> list[dict[str, Any]]:
    with _HISTORY_LOCK:
        data = read_json_safe(history_path, default=[])
        if not isinstance(data, list):
            return []
        cleaned: list[dict[str, Any]] = []
        for item in data:
            if isinstance(item, dict):
                if "id" not in item:
                    item = {**item, "id": uuid.uuid4().hex[:10]}
                cleaned.append(item)
        return cleaned


def append_history_file(history_path: Path, entry: dict[str, Any], limit: int = 200) -> dict[str, Any]:
    with _HISTORY_LOCK:
        history = load_history_file(history_path)
        filesize_bytes = int(entry.get("filesize_bytes") or 0)
        file_path = str(entry.get("path") or "")
        if filesize_bytes <= 0 and file_path and os.path.isfile(file_path):
            try:
                filesize_bytes = os.path.getsize(file_path)
            except OSError:
                filesize_bytes = 0

        item = {
            "id": str(entry.get("id") or uuid.uuid4().hex[:10]),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
            **entry,
            "filesize_bytes": filesize_bytes,
        }
        history.insert(0, item)
        history = history[:limit]
        try:
            write_json_atomic(history_path, history)
        except OSError as exc:
            logging.error("Failed to persist history to %s: %s", history_path, exc)
        return item


def delete_history_entry(history_path: Path, entry_id: str) -> bool:
    with _HISTORY_LOCK:
        history = load_history_file(history_path)
        new_history = [item for item in history if item.get("id") != entry_id]
        if len(new_history) == len(history):
            return False
        try:
            write_json_atomic(history_path, new_history)
            return True
        except OSError as exc:
            logging.error("Failed to update history at %s: %s", history_path, exc)
            return False


def clear_history_file(history_path: Path) -> None:
    with _HISTORY_LOCK:
        if history_path.exists():
            try:
                history_path.unlink()
            except OSError as exc:
                logging.warning("Failed to clear history %s: %s", history_path, exc)


def load_queue_file(queue_path: Path) -> list[DownloadTask]:
    with _QUEUE_LOCK:
        data = read_json_safe(queue_path, default=[])
        if not isinstance(data, list):
            return []
        tasks: list[DownloadTask] = []
        for raw in data:
            task = DownloadTask.from_dict(raw)
            if task is not None:
                tasks.append(task)
        return tasks


def save_queue_file(queue_path: Path, tasks: list[DownloadTask]) -> None:
    with _QUEUE_LOCK:
        payload = [task.to_dict() for task in tasks]
        try:
            write_json_atomic(queue_path, payload)
        except OSError as exc:
            logging.error("Failed to save queue to %s: %s", queue_path, exc)
