from __future__ import annotations

import io
import itertools
import logging
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Callable
import urllib.request

from PIL import Image
import yt_dlp
from yt_dlp.utils import download_range_func

import config as app_config
from config import FILENAME_TEMPLATES
from core.errors import FFmpegMissingError, strip_ansi
from core.ffmpeg import FFmpegInfo, find_ffmpeg_location, get_ffmpeg_info
from core.models import VideoInfo
from core.validators import (
    is_safe_http_url,
    is_valid_url,
    parse_rate_limit,
    parse_time_range,
    parse_time_to_seconds,
    validate_proxy_url,
    validate_subtitle_langs,
)

_logger = logging.getLogger("quickgrab.ytdlp")

MAX_THUMBNAIL_BYTES = 5 * 1024 * 1024  # 5 MB safety limit

QUALITY_OPTIONS: list[tuple[str, str]] = [
    ("best", "Best Quality"),
    ("2160", "4K (2160p)"),
    ("1440", "2K (1440p)"),
    ("1080", "1080p Full HD"),
    ("720", "720p HD"),
    ("480", "480p"),
    ("360", "360p"),
]

FORMAT_OPTIONS: list[tuple[str, str]] = [
    ("mp4", "Video (MP4)"),
    ("mkv", "Video (MKV)"),
    ("webm", "Video (WebM)"),
    ("mp3", "Audio (MP3 - 320k)"),
    ("m4a", "Audio (M4A)"),
    ("wav", "Audio (WAV)"),
]

AUDIO_FORMATS = {"mp3", "m4a", "wav"}

COOKIE_OPTIONS: list[tuple[str, str]] = [
    ("none", "Cookies: Off"),
    ("firefox", "Cookies: Firefox"),
    ("edge", "Cookies: Edge"),
    ("chrome", "Cookies: Chrome"),
    ("brave", "Cookies: Brave"),
    ("opera", "Cookies: Opera"),
    ("vivaldi", "Cookies: Vivaldi"),
]


class _YtdlpLogger:
    """Routes yt-dlp warnings and errors to QuickGrab's rotating log file."""

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        cleaned = strip_ansi(msg).strip()
        if cleaned:
            _logger.warning("yt-dlp: %s", cleaned)

    def error(self, msg: str) -> None:
        cleaned = strip_ansi(msg).strip()
        if cleaned:
            _logger.error("yt-dlp: %s", cleaned)


def get_yt_dlp_version() -> str:
    return getattr(yt_dlp.version, "__version__", "unknown")


def _format_duration(seconds: int | float | None) -> str:
    if not seconds or seconds <= 0:
        return "--:--"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def fetch_thumbnail_image(thumbnail_url: str, size: tuple[int, int] = (160, 90)) -> Image.Image | None:
    if not thumbnail_url or not is_safe_http_url(thumbnail_url):
        return None
    try:
        req = urllib.request.Request(
            thumbnail_url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read(MAX_THUMBNAIL_BYTES + 1)
        if not raw or len(raw) > MAX_THUMBNAIL_BYTES:
            return None
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img.thumbnail(size, Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", size, (15, 23, 42))
        offset_x = (size[0] - img.width) // 2
        offset_y = (size[1] - img.height) // 2
        canvas.paste(img, (offset_x, offset_y))
        return canvas
    except Exception:
        return None


def _build_common_opts(
    cookie_browser: str = "none",
    playlist_mode: bool = False,
    proxy_url: str = "",
) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": False,
        "logger": _YtdlpLogger(),
        "noplaylist": not playlist_mode,
        "socket_timeout": 20,
        "extractor_retries": 3,
        "color": {"stderr": "never", "stdout": "never"},
    }
    ffmpeg_loc = find_ffmpeg_location()
    if ffmpeg_loc:
        opts["ffmpeg_location"] = ffmpeg_loc
    if app_config.ENABLE_BROWSER_COOKIES and cookie_browser and cookie_browser != "none":
        opts["cookiesfrombrowser"] = (cookie_browser,)
    clean_proxy = validate_proxy_url(proxy_url) if proxy_url else ""
    if clean_proxy:
        opts["proxy"] = clean_proxy
    return opts


def _estimate_filesize(info: dict[str, Any]) -> int | None:
    direct = info.get("filesize") or info.get("filesize_approx")
    if isinstance(direct, (int, float)) and direct > 0:
        return int(direct)
    best_video = 0
    best_audio = 0
    for fmt in info.get("formats") or []:
        size = fmt.get("filesize") or fmt.get("filesize_approx") or 0
        if not isinstance(size, (int, float)) or size <= 0:
            continue
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        if vcodec and vcodec != "none":
            best_video = max(best_video, int(size))
        elif acodec and acodec != "none":
            best_audio = max(best_audio, int(size))
    total = best_video + best_audio
    return total if total > 0 else None


def fetch_video_info(
    url: str,
    cookie_browser: str = "none",
    playlist_mode: bool = False,
    proxy_url: str = "",
) -> VideoInfo:
    if not is_valid_url(url):
        raise ValueError("Please provide a valid http:// or https:// video URL.")

    opts = _build_common_opts(cookie_browser, playlist_mode=playlist_mode, proxy_url=proxy_url)
    opts["skip_download"] = True
    if playlist_mode:
        opts["extract_flat"] = "in_playlist"
        opts["playlistend"] = 50
    else:
        opts["extract_flat"] = False

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("Could not retrieve video metadata.")

    entries = info.get("entries")
    if entries is not None:
        entry_list = [e for e in itertools.islice(entries, 50) if isinstance(e, dict)]
        first = entry_list[0] if entry_list else {}
        total_count = info.get("playlist_count") or len(entry_list)
        return VideoInfo(
            title=info.get("title") or first.get("title") or "Playlist",
            uploader=info.get("uploader") or info.get("channel") or "",
            duration_text=f"{total_count} videos",
            available_heights=[],
            thumbnail_url=info.get("thumbnail") or first.get("thumbnail"),
            is_playlist=True,
            playlist_count=int(total_count),
            extractor=info.get("extractor_key") or "",
            webpage_url=info.get("webpage_url") or url,
        )

    heights: set[int] = set()
    for fmt in info.get("formats") or []:
        h = fmt.get("height")
        vcodec = fmt.get("vcodec")
        if isinstance(h, int) and h > 0 and vcodec != "none":
            heights.add(h)

    raw_duration = info.get("duration")
    duration_seconds = float(raw_duration) if isinstance(raw_duration, (int, float)) and raw_duration > 0 else None
    has_subs = bool(info.get("subtitles") or info.get("automatic_captions"))

    return VideoInfo(
        title=info.get("title") or "Untitled Video",
        uploader=info.get("uploader") or info.get("channel") or "",
        duration_text=_format_duration(duration_seconds),
        available_heights=sorted(heights, reverse=True),
        thumbnail_url=info.get("thumbnail"),
        is_playlist=False,
        playlist_count=1,
        extractor=info.get("extractor_key") or "",
        duration_seconds=duration_seconds,
        webpage_url=info.get("webpage_url") or url,
        filesize_approx=_estimate_filesize(info),
        has_subtitles=has_subs,
    )


def build_format_selector(quality: str, container: str, has_ffmpeg: bool = True) -> str:
    if container in AUDIO_FORMATS or quality == "audio":
        return "bestaudio/best"
    if not has_ffmpeg:
        if quality == "best":
            return "b[ext=mp4]/b/best" if container == "mp4" else "b/best"
        if container == "mp4":
            return f"b[height<={quality}][ext=mp4]/b[height<={quality}]/b[ext=mp4]/best"
        return f"b[height<={quality}]/b/best"

    if quality == "best":
        if container == "mp4":
            return "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/best"
        return "bv*+ba/best"
    if container == "mp4":
        return (
            f"bv*[height<={quality}][ext=mp4]+ba[ext=m4a]/"
            f"b[height<={quality}][ext=mp4]/"
            f"bv*[height<={quality}]+ba/"
            f"b[height<={quality}]/best"
        )
    return f"bv*[height<={quality}]+ba/b[height<={quality}]/best"


def download_video(
    url: str,
    download_dir: str,
    quality: str = "best",
    container: str = "mp4",
    cookie_browser: str = "none",
    playlist_mode: bool = False,
    download_subtitles: bool = False,
    subtitle_langs: str = "en",
    trim_start: str = "",
    trim_end: str = "",
    filename_template_key: str = "title_id",
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    rate_limit: str = "",
    proxy_url: str = "",
    concurrent_fragments: int = 4,
    embed_metadata: bool = True,
    embed_thumbnail: bool = False,
) -> tuple[str, str]:
    if not is_valid_url(url):
        raise ValueError("Please provide a valid http:// or https:// video URL.")

    if cancel_check and cancel_check():
        raise yt_dlp.utils.DownloadCancelled("Download cancelled by user.")

    trim_range = parse_time_range(trim_start, trim_end)
    rate_limit_bytes = parse_rate_limit(rate_limit)
    clean_proxy = validate_proxy_url(proxy_url)

    has_ffmpeg = bool(find_ffmpeg_location())
    if container in AUDIO_FORMATS and not has_ffmpeg:
        raise FFmpegMissingError(
            f"FFmpeg is required to extract {container.upper()} audio."
        )
    if trim_range is not None and not has_ffmpeg:
        raise FFmpegMissingError("FFmpeg is required for clip trimming.")

    os.makedirs(download_dir, exist_ok=True)
    downloaded_files: list[str] = []
    postprocessed_files: list[str] = []

    def progress_hook(d: dict[str, Any]) -> None:
        if cancel_check and cancel_check():
            raise yt_dlp.utils.DownloadCancelled("Download cancelled by user.")

        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = (downloaded / total) if total > 0 else 0.0
            speed = strip_ansi(str(d.get("_speed_str") or "")).strip()
            eta = strip_ansi(str(d.get("_eta_str") or "")).strip()
            info_dict = d.get("info_dict") or {}
            idx = info_dict.get("playlist_index")
            count = info_dict.get("n_entries")

            prefix = f"[{idx}/{count}] " if idx and count else ""
            parts = [f"{prefix}Downloading {pct * 100:.0f}%"]
            if speed and speed.lower() != "unknown":
                parts.append(speed)
            if eta and eta.lower() != "unknown":
                parts.append(f"ETA {eta}")
            if on_progress:
                on_progress(min(max(pct, 0.0), 1.0), " • ".join(parts))
        elif status == "finished":
            filename = d.get("filename")
            if filename:
                downloaded_files.append(str(filename))
            if on_progress:
                on_progress(1.0, "Processing & merging...")

    def postprocessor_hook(d: dict[str, Any]) -> None:
        if cancel_check and cancel_check():
            raise yt_dlp.utils.DownloadCancelled("Download cancelled by user.")
        status = d.get("status")
        info_dict = d.get("info_dict") or {}
        if status == "started" and on_progress:
            pp_name = str(d.get("postprocessor") or "")
            label = "Converting audio..." if "ExtractAudio" in pp_name else "Processing & merging..."
            on_progress(1.0, label)
        elif status == "finished":
            filepath = info_dict.get("filepath")
            if filepath:
                postprocessed_files.append(str(filepath))

    _, tmpl = FILENAME_TEMPLATES.get(filename_template_key, FILENAME_TEMPLATES["title_id"])
    opts = _build_common_opts(cookie_browser, playlist_mode=playlist_mode, proxy_url=clean_proxy)
    opts.update(
        {
            "format": build_format_selector(quality, container, has_ffmpeg=has_ffmpeg),
            "outtmpl": os.path.join(download_dir, tmpl),
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "windowsfilenames": True,
            "continuedl": True,
            "retries": 5,
            "fragment_retries": 5,
            "file_access_retries": 3,
            "concurrent_fragment_downloads": max(1, min(8, int(concurrent_fragments))),
        }
    )

    if rate_limit_bytes is not None:
        opts["ratelimit"] = rate_limit_bytes

    if trim_range is not None:
        opts["download_ranges"] = download_range_func(None, [trim_range])
        opts["force_keyframes_at_cuts"] = True

    if download_subtitles and container not in AUDIO_FORMATS:
        langs = validate_subtitle_langs(subtitle_langs)
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = True
        opts["subtitleslangs"] = langs
        opts["embedsubtitles"] = has_ffmpeg and container in {"mp4", "mkv"}

    postprocessors: list[dict[str, Any]] = []
    if container in AUDIO_FORMATS:
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": container,
                "preferredquality": "320" if container == "mp3" else "0",
            }
        )
    elif has_ffmpeg:
        opts["merge_output_format"] = container

    if embed_metadata and has_ffmpeg:
        postprocessors.append({"key": "FFmpegMetadata"})

    if embed_thumbnail and has_ffmpeg and container in {"mp3", "m4a", "mp4", "mkv"}:
        opts["writethumbnail"] = True
        postprocessors.append({"key": "EmbedThumbnail"})

    if postprocessors:
        opts["postprocessors"] = postprocessors

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = (info or {}).get("title") or "Video"

        if info and "entries" in info:
            return download_dir, title

        # 1. Prefer accurate filepath reported by postprocessor hooks
        for candidate in reversed(postprocessed_files):
            if candidate and os.path.exists(candidate):
                return candidate, title

        # 2. Prefer yt-dlp's own requested_downloads filepath
        requested = (info or {}).get("requested_downloads") or []
        for req_item in requested:
            if isinstance(req_item, dict):
                fp = req_item.get("filepath")
                if fp and os.path.exists(fp):
                    return str(fp), title

        # 3. Fallback to prepared filename + container extension
        final_path = ydl.prepare_filename(info)
        if container in AUDIO_FORMATS:
            final_path = str(Path(final_path).with_suffix(f".{container}"))
        else:
            container_candidate = str(Path(final_path).with_suffix(f".{container}"))
            if os.path.exists(container_candidate):
                final_path = container_candidate

    resolved = final_path if os.path.exists(final_path) else (downloaded_files[-1] if downloaded_files else download_dir)
    return resolved, title


def update_yt_dlp() -> tuple[bool, str]:
    if getattr(sys, "frozen", False):
        return False, "In the standalone app, updates are delivered via 'Update App'."
    before_ver = get_yt_dlp_version()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return False, proc.stderr.strip() or proc.stdout.strip() or "Failed to update yt-dlp."

        # Query newly installed version in a fresh interpreter so we don't report stale in-memory version
        new_ver = before_ver
        try:
            ver_proc = subprocess.run(
                [sys.executable, "-c", "import yt_dlp; print(yt_dlp.version.__version__)"],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if ver_proc.returncode == 0 and ver_proc.stdout.strip():
                new_ver = ver_proc.stdout.strip()
        except Exception:
            pass

        if new_ver != before_ver:
            return True, f"yt-dlp updated to v{new_ver}! Restart QuickGrab to activate the new version."
        return True, f"yt-dlp is already up to date (v{new_ver})."
    except Exception as exc:
        return False, str(exc)


__all__ = [
    "AUDIO_FORMATS",
    "COOKIE_OPTIONS",
    "FFmpegInfo",
    "FORMAT_OPTIONS",
    "QUALITY_OPTIONS",
    "VideoInfo",
    "_build_common_opts",
    "build_format_selector",
    "download_video",
    "fetch_thumbnail_image",
    "fetch_video_info",
    "find_ffmpeg_location",
    "get_ffmpeg_info",
    "get_yt_dlp_version",
    "parse_time_range",
    "parse_time_to_seconds",
    "update_yt_dlp",
]
