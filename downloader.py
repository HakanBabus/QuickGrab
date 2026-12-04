import io
import itertools
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image
import yt_dlp
from yt_dlp.utils import download_range_func

from config import FILENAME_TEMPLATES


QUALITY_OPTIONS: list[tuple[str, str]] = [
    ("best", "En İyi Kalite"),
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
    ("mp3", "Ses (MP3 - 320k)"),
    ("m4a", "Ses (M4A)"),
    ("wav", "Ses (WAV)"),
]

AUDIO_FORMATS = {"mp3", "m4a", "wav"}

COOKIE_OPTIONS: list[tuple[str, str]] = [
    ("none", "Çerez: Kapalı"),
    ("firefox", "Çerez: Firefox"),
    ("edge", "Çerez: Edge"),
    ("chrome", "Çerez: Chrome"),
    ("brave", "Çerez: Brave"),
    ("opera", "Çerez: Opera"),
    ("vivaldi", "Çerez: Vivaldi"),
]


@dataclass
class VideoInfo:
    title: str
    uploader: str
    duration_text: str
    available_heights: list[int]
    thumbnail_url: str | None = None
    is_playlist: bool = False
    playlist_count: int = 0
    extractor: str = ""


def get_yt_dlp_version() -> str:
    return getattr(yt_dlp.version, "__version__", "unknown")


_FFMPEG_CACHE_CHECKED = False
_FFMPEG_CACHE_PATH: str | None = None


def find_ffmpeg_location(force_refresh: bool = False) -> str | None:
    global _FFMPEG_CACHE_CHECKED, _FFMPEG_CACHE_PATH
    if _FFMPEG_CACHE_CHECKED and not force_refresh:
        return _FFMPEG_CACHE_PATH

    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        _FFMPEG_CACHE_PATH = str(Path(ffmpeg_path).parent)
        _FFMPEG_CACHE_CHECKED = True
        return _FFMPEG_CACHE_PATH

    winget_packages = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_packages.exists():
        for exe in winget_packages.rglob("ffmpeg.exe"):
            _FFMPEG_CACHE_PATH = str(exe.parent)
            _FFMPEG_CACHE_CHECKED = True
            return _FFMPEG_CACHE_PATH

    _FFMPEG_CACHE_PATH = None
    _FFMPEG_CACHE_CHECKED = True
    return None


def _format_duration(seconds: int | float | None) -> str:
    if not seconds:
        return "--:--"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def parse_time_to_seconds(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise ValueError(f"Geçersiz zaman formatı: '{value}'. Örnek: 00:15 veya 01:30:00")
    nums = [float(p) for p in parts]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


def parse_time_range(start_text: str, end_text: str) -> tuple[float, float] | None:
    start_s = parse_time_to_seconds(start_text)
    end_s = parse_time_to_seconds(end_text)
    if start_s is None and end_s is None:
        return None
    start_val = start_s if start_s is not None else 0.0
    end_val = end_s if end_s is not None else float("inf")
    if end_val <= start_val:
        raise ValueError("Bitiş zamanı başlangıç zamanından büyük olmalıdır.")
    return (start_val, end_val)


def fetch_thumbnail_image(thumbnail_url: str, size: tuple[int, int] = (160, 90)) -> Image.Image | None:
    if not thumbnail_url:
        return None
    try:
        req = urllib.request.Request(
            thumbnail_url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read()
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img.thumbnail(size, Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", size, (15, 23, 42))
        offset_x = (size[0] - img.width) // 2
        offset_y = (size[1] - img.height) // 2
        canvas.paste(img, (offset_x, offset_y))
        return canvas
    except Exception:
        return None


def _build_common_opts(cookie_browser: str = "none", playlist_mode: bool = False) -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": not playlist_mode,
        "socket_timeout": 15,
    }
    ffmpeg_loc = find_ffmpeg_location()
    if ffmpeg_loc:
        opts["ffmpeg_location"] = ffmpeg_loc
    if cookie_browser and cookie_browser != "none":
        opts["cookiesfrombrowser"] = (cookie_browser,)
    return opts


def fetch_video_info(
    url: str,
    cookie_browser: str = "none",
    playlist_mode: bool = False,
) -> VideoInfo:
    opts = _build_common_opts(cookie_browser, playlist_mode=playlist_mode)
    opts["skip_download"] = True
    if playlist_mode:
        opts["extract_flat"] = "in_playlist"
        opts["playlistend"] = 50
    else:
        opts["extract_flat"] = False

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("Video bilgisi alınamadı.")

    entries = info.get("entries")
    if entries is not None:
        entry_list = [e for e in itertools.islice(entries, 50) if isinstance(e, dict)]
        first = entry_list[0] if entry_list else {}
        total_count = info.get("playlist_count") or len(entry_list)
        return VideoInfo(
            title=info.get("title") or first.get("title") or "Oynatma Listesi",
            uploader=info.get("uploader") or info.get("channel") or "",
            duration_text=f"{total_count} video",
            available_heights=[],
            thumbnail_url=info.get("thumbnail") or first.get("thumbnail"),
            is_playlist=True,
            playlist_count=int(total_count),
            extractor=info.get("extractor_key") or "",
        )

    heights: set[int] = set()
    for fmt in info.get("formats") or []:
        h = fmt.get("height")
        vcodec = fmt.get("vcodec")
        if isinstance(h, int) and h > 0 and vcodec != "none":
            heights.add(h)

    return VideoInfo(
        title=info.get("title") or "İsimsiz Video",
        uploader=info.get("uploader") or info.get("channel") or "",
        duration_text=_format_duration(info.get("duration")),
        available_heights=sorted(heights, reverse=True),
        thumbnail_url=info.get("thumbnail"),
        is_playlist=False,
        playlist_count=1,
        extractor=info.get("extractor_key") or "",
    )


def build_format_selector(quality: str, container: str) -> str:
    if container in AUDIO_FORMATS or quality == "audio":
        return "bestaudio/best"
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
    subtitle_langs: str = "tr,en",
    trim_start: str = "",
    trim_end: str = "",
    filename_template_key: str = "title_id",
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[str, str]:
    os.makedirs(download_dir, exist_ok=True)
    downloaded_files: list[str] = []
    trim_range = parse_time_range(trim_start, trim_end)

    def progress_hook(d: dict) -> None:
        if cancel_check and cancel_check():
            raise yt_dlp.utils.DownloadCancelled("Kullanıcı tarafından iptal edildi.")

        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = (downloaded / total) if total > 0 else 0.0
            speed = d.get("_speed_str", "").strip()
            eta = d.get("_eta_str", "").strip()
            idx = d.get("info_dict", {}).get("playlist_index")
            count = d.get("info_dict", {}).get("n_entries")

            prefix = f"[{idx}/{count}] " if idx and count else ""
            parts = [f"{prefix}İndiriliyor... %{pct * 100:.0f}"]
            if speed:
                parts.append(speed)
            if eta and eta != "Unknown":
                parts.append(f"Kalan: {eta}")
            if on_progress:
                on_progress(min(max(pct, 0.0), 1.0), " • ".join(parts))
        elif status == "finished":
            filename = d.get("filename")
            if filename:
                downloaded_files.append(filename)
            if on_progress:
                on_progress(1.0, "İşleniyor / birleştiriliyor...")

    _, tmpl = FILENAME_TEMPLATES.get(filename_template_key, FILENAME_TEMPLATES["title_id"])
    opts = _build_common_opts(cookie_browser, playlist_mode=playlist_mode)
    opts.update(
        {
            "format": build_format_selector(quality, container),
            "outtmpl": os.path.join(download_dir, tmpl),
            "progress_hooks": [progress_hook],
            "windowsfilenames": True,
            "retries": 3,
            "fragment_retries": 3,
        }
    )

    if trim_range is not None:
        opts["download_ranges"] = download_range_func(None, [trim_range])
        opts["force_keyframes_at_cuts"] = True

    if download_subtitles and container not in AUDIO_FORMATS:
        langs = [lang.strip() for lang in subtitle_langs.split(",") if lang.strip()] or ["tr", "en"]
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = True
        opts["subtitleslangs"] = langs
        opts["embedsubtitles"] = container in {"mp4", "mkv"}

    if container in AUDIO_FORMATS:
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": container,
                "preferredquality": "320" if container == "mp3" else "0",
            }
        ]
    else:
        opts["merge_output_format"] = container

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        title = (info or {}).get("title") or "Video"

        if info and "entries" in info:
            return download_dir, title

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
        return False, "Standalone EXE sürümünde güncellemeler 'Uygulamayı Güncelle' üzerinden yapılır."
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return True, "yt-dlp başarıyla güncellendi!"
        return False, proc.stderr.strip() or "Güncelleme başarısız oldu."
    except Exception as exc:
        return False, str(exc)
