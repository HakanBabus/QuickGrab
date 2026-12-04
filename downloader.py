"""Public facade for QuickGrab's download & metadata engine."""

import shutil
import subprocess
import urllib.request

from core.engine import (
    AUDIO_FORMATS,
    COOKIE_OPTIONS,
    FFmpegInfo,
    FORMAT_OPTIONS,
    QUALITY_OPTIONS,
    VideoInfo,
    _build_common_opts,
    build_format_selector,
    download_video,
    fetch_thumbnail_image,
    fetch_video_info,
    find_ffmpeg_location,
    get_ffmpeg_info,
    get_yt_dlp_version,
    parse_time_range,
    parse_time_to_seconds,
    update_yt_dlp,
)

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
    "shutil",
    "subprocess",
    "update_yt_dlp",
    "urllib",
]
