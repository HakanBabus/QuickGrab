# Changelog

All notable changes to QuickGrab are documented in this file.

## [2.0.4] - 2026-12-12

### Bug Fixes
- **Fixed Infinite Loading / Thumbnail `TclError`:** Resolved a CustomTkinter `CTkLabel` image reference crash (`image "pyimageN" doesn't exist`) that permanently froze metadata fetching and progress indicators after loading a video preview and pasting a new link.
- **Prevented Metadata Fetch Starvation & Duplicate Downloads:** Stale metadata/thumbnail workers now bail out early, increased metadata pool concurrency, and blocked pressing `Enter` from spawning duplicate simultaneous downloads while a download is active.
- **UI & Stability Hardening:** Stopped indeterminate progress animations cleanly on download completion/failure/cancellation, preserved `"Fetching Info..."` button state during concurrent fetches, validated trim timestamps before queueing, and guarded folder-open/shutdown edge cases.

## [2.0.3] - 2026-12-04

### Improvements & Safety
- **Browser Cookies Disabled by Default (`ENABLE_BROWSER_COOKIES = False`):** Hid the browser cookie picker and disabled `cookiesfrombrowser` in the engine behind a feature flag while preserving the underlying implementation for future opt-in use.

## [2.0.2] - 2026-12-04

### Improvements & Fixes
- **Clean Silent Install Exit (No Hanging Terminal):** Running `QuickGrab-Setup.exe /SILENT` or `/VERYSILENT` from a terminal, script, or automation agent now exits immediately after installation without keeping parent console/pipe handles open.
- **Explicit Self-Update Relaunch (`/RELAUNCH`):** Self-updates pass `/SILENT /CLOSEAPPLICATIONS /RELAUNCH` and launch `QuickGrab.exe` via `shellexec`, while frozen GUI launches detach inherited stdio handles cleanly.

## [2.0.1] - 2026-12-04

### Improvements & Fixes
- **Automatic Relaunch After Update:** Fixed silent installer self-updates so `QuickGrab.exe --restarted` automatically launches and opens its window as soon as installation finishes (both installed EXE and source installs), with a safe mutex handoff wait window.

## [2.0.0] - 2026-12-04

### Architecture & Foundation Overhaul
- **Modular `core/` Architecture:** Separated business logic out of the UI into dedicated, testable core modules (`models`, `errors`, `validators`, `storage`, `ffmpeg`, `engine`, `manager`, `ipc`).
- **Unified Persistent `DownloadManager`:** Single downloads and batch queue items now run through one thread-safe manager with configurable concurrency (`1–3` simultaneous downloads), per-task cancellation, one-click retry, individual removal, live per-item progress bars, and crash-safe persistence (`queue.json`) that automatically recovers unfinished downloads on restart.
- **Background Downloads & Minimize to Tray:** Closing the window now smoothly hides to the system tray while active downloads continue uninterrupted (configurable in Settings). System tray tooltips dynamically display active download counts.
- **Hardened `yt-dlp` Download Engine:**
  - Enabled automatic download resume (`continuedl`), higher retry resilience (`retries`, `fragment_retries`, `extractor_retries`), concurrent fragment downloads, ANSI escape stripping, and structured `yt-dlp` warning/error routing to `quickgrab.log`.
  - Accurate final filepath resolution via `postprocessor_hooks` and `requested_downloads`.
  - Pre-flight FFmpeg validation for audio extraction and clip trimming, plus graceful single-stream progressive fallback when FFmpeg is unavailable.
  - Added optional speed limiting, HTTP/SOCKS5 proxy support, embedded media metadata, and embedded cover thumbnail support.
- **Actionable Error Classification:** Raw `yt-dlp` tracebacks are translated into clear, user-friendly English messages with actionable recovery tips (cookie locks, bot checks/HTTP 429, login walls, geo-blocks, FFmpeg missing, disk space, network timeouts).
- **Thread-Safe Atomic Storage & Config Validation:** Unique temporary files with `fsync` and Windows lock retries, `RLock` synchronization across config/history/queue stores, corrupt JSON backup recovery (`.corrupt`), and automatic fallback if the configured download folder becomes unavailable.
- **Comprehensive FFmpeg Discovery:** Automatically detects FFmpeg and FFprobe across bundled directories, `PATH`, WinGet, Scoop, Chocolatey, and standard Windows install paths, displaying version and source in Settings.
- **Reliable Single-Instance & Authenticated IPC:** Upgraded to a Windows Named Mutex + authenticated localhost IPC protocol with automatic ephemeral port fallback and CLI URL forwarding (`QuickGrab.exe <url>`).
- **Hardened Self-Updater:** Added Zip Slip path-traversal protection, streaming chunked downloads, PE executable validation, and automatic SHA-256 checksum verification (`SHA256SUMS.txt`).
- **Full English UI & UX Polish:** Standardized the entire interface, notifications, tray menu, and diagnostics in English; added an inline Update Available banner, history search & single-item delete, live trim duration validation, keyboard shortcuts (`Ctrl+L`, `Ctrl+1/2/3`), fast C-accelerated icon generation, and global crash logging hooks.

## [1.3.0] - 2026-12-04

### Improvements & Fixes
- Added Windows installer (`QuickGrab-Setup.exe`) using PyInstaller `--onedir` + Inno Setup (no admin rights required).
- Moved frozen app storage to `%LOCALAPPDATA%\QuickGrab`.
- Opened window directly on manual launch while starting minimized in tray on Windows startup (`--minimized`).
- Added silent in-place self-updating for installed builds.

## [1.2.1] - 2026-12-04

### Improvements
- Displayed app version prominently in the titlebar, header badge, Settings tab, and system tray tooltip.

## [1.2.0] - 2026-12-04

### Features & Improvements
- Added self-updater via GitHub Releases and Git `main` branch.
- Introduced Midnight Obsidian dark theme, segmented pill navigation, and supersampled app icon.
- Fixed Windows taskbar icon and toast notification AppUserModelID.
- Added thread-safe callback dispatcher and initial test suite.

## [1.1.0] - 2026-12-04

### Improvements
- Added background pre-warming and smooth fade-in window presentation.
- Decoupled thumbnail fetching from metadata loading and cached FFmpeg discovery.
- Added atomic JSON writes, rotating log files, and GitHub Actions CI.

## [1.0.0] - 2026-12-04

### Initial Release
- Global hotkeys (`Ctrl+Alt+D` / `Alt+Shift+D`), system tray integration, and single-instance support.
- Video (`MP4`, `MKV`, `WebM`) and audio (`MP3`, `M4A`, `WAV`) downloads, clip trimming, subtitles, playlists, batch queue, history, and browser cookies.
