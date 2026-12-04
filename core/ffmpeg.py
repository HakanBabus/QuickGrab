from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading


@dataclass(frozen=True)
class FFmpegInfo:
    available: bool
    ffmpeg_dir: str | None = None
    ffmpeg_exe: str | None = None
    ffprobe_exe: str | None = None
    version: str | None = None
    source: str = "none"


_LOCK = threading.RLock()
_CACHE_CHECKED = False
_CACHE_INFO = FFmpegInfo(available=False)


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _probe_version(ffmpeg_exe: str) -> str | None:
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout:
            first_line = proc.stdout.splitlines()[0]
            match = re.search(r"ffmpeg version\s+([^\s]+)", first_line, re.IGNORECASE)
            if match:
                return match.group(1)
    except Exception:
        pass
    return None


def _build_info(ffmpeg_exe: Path, source: str) -> FFmpegInfo:
    ffmpeg_dir = ffmpeg_exe.parent
    probe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    ffprobe = ffmpeg_dir / probe_name
    return FFmpegInfo(
        available=True,
        ffmpeg_dir=str(ffmpeg_dir),
        ffmpeg_exe=str(ffmpeg_exe),
        ffprobe_exe=str(ffprobe) if ffprobe.exists() else shutil.which("ffprobe"),
        version=_probe_version(str(ffmpeg_exe)),
        source=source,
    )


def _candidate_locations() -> list[tuple[Path, str]]:
    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    app_dir = _app_dir()
    home = Path.home()
    candidates: list[tuple[Path, str]] = [
        (app_dir / "ffmpeg" / exe_name, "bundled"),
        (app_dir / "bin" / exe_name, "bundled"),
        (app_dir / exe_name, "bundled"),
        (home / "scoop" / "shims" / exe_name, "scoop"),
        (home / "scoop" / "apps" / "ffmpeg" / "current" / "bin" / exe_name, "scoop"),
        (Path(r"C:\ProgramData\chocolatey\bin") / exe_name, "chocolatey"),
        (Path(r"C:\ffmpeg\bin") / exe_name, "system"),
        (Path(r"C:\Program Files\ffmpeg\bin") / exe_name, "system"),
    ]
    return candidates


def get_ffmpeg_info(force_refresh: bool = False) -> FFmpegInfo:
    global _CACHE_CHECKED, _CACHE_INFO
    with _LOCK:
        if _CACHE_CHECKED and not force_refresh:
            return _CACHE_INFO

        # 1. Bundled alongside QuickGrab first (highest priority)
        for path, source in _candidate_locations():
            if source == "bundled" and path.is_file():
                _CACHE_INFO = _build_info(path, source)
                _CACHE_CHECKED = True
                return _CACHE_INFO

        # 2. System PATH
        which_path = shutil.which("ffmpeg")
        if which_path:
            _CACHE_INFO = _build_info(Path(which_path), "path")
            _CACHE_CHECKED = True
            return _CACHE_INFO

        # 3. WinGet package directory on Windows
        local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        winget_packages = local_app_data / "Microsoft" / "WinGet" / "Packages"
        if winget_packages.exists():
            try:
                for exe in winget_packages.rglob("ffmpeg.exe"):
                    if exe.is_file():
                        _CACHE_INFO = _build_info(exe, "winget")
                        _CACHE_CHECKED = True
                        return _CACHE_INFO
            except OSError:
                pass

        # 4. Scoop, Chocolatey, and common install locations
        for path, source in _candidate_locations():
            if source != "bundled" and path.is_file():
                _CACHE_INFO = _build_info(path, source)
                _CACHE_CHECKED = True
                return _CACHE_INFO

        _CACHE_INFO = FFmpegInfo(available=False)
        _CACHE_CHECKED = True
        return _CACHE_INFO


def find_ffmpeg_location(force_refresh: bool = False) -> str | None:
    return get_ffmpeg_info(force_refresh=force_refresh).ffmpeg_dir
