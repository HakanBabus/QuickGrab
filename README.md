<div align="center">

# ⚡ QuickGrab

### **A Modern Windows Desktop Video & Audio Downloader for 1000+ Sites — One Shortcut Away**

Say goodbye to ad-filled download websites, bloated browser extensions, and tedious CLI commands.<br/>
Copy any link, press **`Ctrl + Alt + D`**, and grab it in seconds.

<p>
  <a href="https://github.com/HakanBabus/QuickGrab/releases/latest">
    <img src="https://img.shields.io/github/v/release/HakanBabus/QuickGrab?style=for-the-badge&logo=github&label=Download&color=3B82F6" alt="Latest Release" />
  </a>
  <a href="https://github.com/HakanBabus/QuickGrab/actions/workflows/ci.yml">
    <img src="https://img.shields.io/github/actions/workflow/status/HakanBabus/QuickGrab/ci.yml?style=for-the-badge&label=CI" alt="CI Status" />
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Engine-yt--dlp%20%2B%20FFmpeg-EF4444?style=for-the-badge&logo=ffmpeg&logoColor=white" alt="yt-dlp + FFmpeg" />
  <img src="https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge&logo=opensourceinitiative&logoColor=white" alt="MIT License" />
</p>

[⬇️ Download](https://github.com/HakanBabus/QuickGrab/releases/latest) •
[✨ Features](#-features) •
[🌐 Platforms](#-supported-platforms) •
[🚀 Quick Start](#-quick-start) •
[⌨️ Shortcuts](#️-keyboard-shortcuts) •
[❓ FAQ](#-faq)

</div>

---

## ✨ Features

<table>
  <tr>
    <td width="50%">
      <h3>⚡ Instant & Flicker-Free Launch</h3>
      Pre-warmed in the background and painted off-screen before revealing with a smooth fade-in. Continues active downloads silently in the system tray when minimized.
    </td>
    <td width="50%">
      <h3>🎯 Global Hotkeys & System Tray</h3>
      Summon QuickGrab from any app with <code>Ctrl + Alt + D</code> or <code>Alt + Shift + D</code>, or pass a URL directly via CLI.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>🎬 Up to 4K Video & 320k Audio</h3>
      <b>Video:</b> <code>MP4</code>, <code>MKV</code>, <code>WebM</code> (360p → 4K 2160p)<br/>
      <b>Audio:</b> <code>MP3 (320 kbps)</code>, <code>M4A</code>, <code>WAV</code> + Metadata & Cover Art
    </td>
    <td width="50%">
      <h3>✂️ Clip Trimming, Subtitles & Playlists</h3>
      Download exact segments (e.g. <code>00:15 – 01:30</code>) with duration validation, embed subtitles automatically, and grab entire playlists.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>📋 Persistent Multi-Worker Queue & Searchable History</h3>
      Run 1–3 concurrent downloads with live per-item progress bars, cancel/retry controls, crash-safe queue persistence, and instant history search.
    </td>
    <td width="50%">
      <h3>🛡️ Verified Self-Updater, Cookies & Network Controls</h3>
      SHA-256 verified updates, browser cookies (Firefox, Edge, Chrome, Brave, Opera, Vivaldi), speed limits, proxy support, and actionable error tips.
    </td>
  </tr>
</table>

---

## 🌐 Supported Platforms

QuickGrab natively recognizes **22+ popular platforms** with live color-coded badges, and supports **1000+ additional websites** out of the box via `yt-dlp`:

<div align="center">

![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=flat-square&logo=youtube&logoColor=white)
![Instagram](https://img.shields.io/badge/Instagram-E1306C?style=flat-square&logo=instagram&logoColor=white)
![TikTok](https://img.shields.io/badge/TikTok-000000?style=flat-square&logo=tiktok&logoColor=white)
![X](https://img.shields.io/badge/X%20%2F%20Twitter-111827?style=flat-square&logo=x&logoColor=white)
![Reddit](https://img.shields.io/badge/Reddit-FF4500?style=flat-square&logo=reddit&logoColor=white)
![Twitch](https://img.shields.io/badge/Twitch-9146FF?style=flat-square&logo=twitch&logoColor=white)
![Kick](https://img.shields.io/badge/Kick-22C55E?style=flat-square&logo=kick&logoColor=black)
![Facebook](https://img.shields.io/badge/Facebook-1877F2?style=flat-square&logo=facebook&logoColor=white)
![Threads](https://img.shields.io/badge/Threads-374151?style=flat-square&logo=threads&logoColor=white)
![Pinterest](https://img.shields.io/badge/Pinterest-E60023?style=flat-square&logo=pinterest&logoColor=white)
![Vimeo](https://img.shields.io/badge/Vimeo-1AB7EA?style=flat-square&logo=vimeo&logoColor=white)
![Dailymotion](https://img.shields.io/badge/Dailymotion-0066DC?style=flat-square&logo=dailymotion&logoColor=white)
![SoundCloud](https://img.shields.io/badge/SoundCloud-FF5500?style=flat-square&logo=soundcloud&logoColor=white)
![Bandcamp](https://img.shields.io/badge/Bandcamp-1DA0C3?style=flat-square&logo=bandcamp&logoColor=white)
![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=flat-square&logo=linkedin&logoColor=white)
![Snapchat](https://img.shields.io/badge/Snapchat-CA8A04?style=flat-square&logo=snapchat&logoColor=white)
![Bilibili](https://img.shields.io/badge/Bilibili-00A1D6?style=flat-square&logo=bilibili&logoColor=white)
![Loom](https://img.shields.io/badge/Loom-625DF5?style=flat-square&logo=loom&logoColor=white)
![Streamable](https://img.shields.io/badge/Streamable-0F90FA?style=flat-square)
![VK](https://img.shields.io/badge/VK-0077FF?style=flat-square&logo=vk&logoColor=white)
![Bluesky](https://img.shields.io/badge/Bluesky-0285FF?style=flat-square&logo=bluesky&logoColor=white)
![Rumble](https://img.shields.io/badge/Rumble-85C742?style=flat-square&logo=rumble&logoColor=white)

</div>

---

## 🚀 Quick Start

1. Download and run **`QuickGrab-Setup.exe`** from the [**Latest Release**](https://github.com/HakanBabus/QuickGrab/releases/latest) (no Python or admin rights required).
2. Launch **QuickGrab** from your Desktop or Start Menu — or press **`Ctrl + Alt + D`** from anywhere!

> **Silent / Automated Install (PowerShell / CLI):**
> ```powershell
> .\QuickGrab-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
> ```
> Exits immediately when installation finishes with zero hanging console handles. Pass `/RELAUNCH` if you also want QuickGrab to launch automatically afterward.

> **Recommended (for 1080p/4K merging, clip trimming & MP3 extraction):** Install FFmpeg with `winget install Gyan.FFmpeg`. QuickGrab automatically discovers FFmpeg from `PATH`, WinGet, Scoop, Chocolatey, or a bundled folder.

<details>
<summary><b>🛠 Run from Source (Developers)</b></summary>

```powershell
git clone https://github.com/HakanBabus/QuickGrab.git
cd QuickGrab
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

- **Add Windows Startup & Start Menu shortcuts:** `powershell -ExecutionPolicy Bypass -File .\Install-Startup.ps1` (use `-Uninstall` to remove)
- **Run tests:** `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`

</details>

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Alt + D` | Open / bring QuickGrab to front from anywhere |
| `Alt + Shift + D` | Alternative global hotkey |
| `Ctrl + L` | Focus and select the URL bar |
| `Ctrl + 1 / 2 / 3` | Switch between Download, Queue & History, and Settings tabs |
| `Enter` | Start downloading immediately from the URL bar |
| `Esc` | Smoothly hide the window to the system tray |

---

## 📁 Project Structure

```text
QuickGrab/
├── core/
│   ├── models.py              # Typed domain models (DownloadTask, VideoInfo, DownloadProgress, TaskStatus)
│   ├── errors.py              # Structured error classification & actionable user hints
│   ├── validators.py          # Strict URL, platform, playlist, trim, speed limit & proxy validation
│   ├── storage.py             # Thread-safe atomic JSON persistence, schema validation & crash recovery
│   ├── ffmpeg.py              # Multi-source FFmpeg/FFprobe discovery & version probing
│   ├── engine.py              # Hardened yt-dlp download & metadata engine with resume & fallback
│   ├── manager.py             # Unified persistent multi-worker DownloadManager
│   └── ipc.py                 # Single-instance Named Mutex & authenticated localhost IPC
├── app.py                     # System tray, global hotkeys, crash hooks & app lifecycle
├── ui.py                      # Modern dark-mode UI (Download • Queue & History • Settings)
├── config.py                  # Configuration & data path facade
├── downloader.py              # Download engine facade
├── updater.py                 # Hardened self-updater (Zip Slip protection, streaming, SHA-256 check)
├── installer.iss              # Inno Setup Windows installer definition
├── Start-QuickGrab.vbs        # Windowless Windows launcher
├── Install-Startup.ps1        # Windows Startup & Start Menu shortcut installer/uninstaller
├── requirements.txt           # Python dependencies
├── tests/                     # Comprehensive unit, concurrency, engine, manager, IPC & UI tests
└── .github/workflows/
    ├── ci.yml                 # Automated Windows CI (Python 3.11–3.13)
    └── release.yml            # Automated QuickGrab-Setup.exe + SHA256SUMS.txt release builder
```

---

## ❓ FAQ

<details>
<summary><b>Instagram, X, or age-restricted YouTube videos fail to download</b></summary>

Select the browser where you're signed in under **Browser Cookies** (`Firefox`, `Edge`, `Chrome`, `Brave`, `Opera`, or `Vivaldi`) and click the `↻` button. If Chrome or Edge locks its cookie database while open, either close the browser briefly or use Firefox cookies.

</details>

<details>
<summary><b>I see an "FFmpeg Missing" badge</b></summary>

Run `winget install Gyan.FFmpeg` in PowerShell, then open **Settings & Engine** and click **Refresh FFmpeg**. Standard progressive video downloads still work without FFmpeg, while 4K/1080p merging, clip trimming, and MP3/M4A/WAV extraction require FFmpeg.

</details>

<details>
<summary><b>How do I update QuickGrab or yt-dlp?</b></summary>

QuickGrab automatically checks for new releases on startup and displays an inline update banner when a newer version is available. You can also update anytime from **Settings & Engine → Update App** (or right-click the tray icon → **Check for App Updates**). Source installs can update `yt-dlp` directly via **Update yt-dlp**.

</details>

---

## 🤝 Contributing

Contributions are welcome! Check out [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on setting up your dev environment and submitting pull requests.

## 📄 License

Distributed under the [MIT License](LICENSE).
