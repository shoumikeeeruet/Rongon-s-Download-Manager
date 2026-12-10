# Rongon's Download Manager (RDM)

A fast, free download manager for Windows - like IDM, with some extra things IDM does not have.

## Download

Go to **[Releases → Latest build](../../releases/tag/latest)** and get:

| File | What it is |
|---|---|
| `Rongons-Download-Manager-Setup.exe` | Installer (recommended) |
| `Rongons-Download-Manager-Portable.zip` | No install - unzip and run `RongonsDM.exe` |
| `RDM-Browser-Extension.zip` | Chrome / Edge / Brave extension |

> Windows SmartScreen may warn because the app is not signed. Click **More info → Run anyway**.

## Features

**Fast downloads**
- Splits each file into up to 32 parts and downloads them at the same time.
- **Dynamic splitting:** when one part finishes, it takes half of the slowest part, so all connections stay busy until the end.
- Pause and resume anytime - even after closing the app or restarting the PC.
- Auto retry when the internet drops. Checks if the file on the server changed.

**Browser integration (Chrome, Edge, Brave)**
- Catches downloads from the browser automatically and sends them to RDM.
- **"Download this video" button** appears on top of any video player (like IDM). Click it, or open ▾ to choose quality (1080p, 720p, MP3...).
- Right-click menu: *Download link*, *Download all links on this page*, *Grab video from this page*.
- Finds videos/audio a page plays and lists them in the extension popup.
- Sends your browser cookies, so downloads that need login also work.

**Video grabber**
- YouTube, Facebook, Instagram, X/Twitter, TikTok, Vimeo and 1000+ sites (powered by yt-dlp).
- Choose quality: 4K, 1080p, 720p ... or **Audio only (MP3)**.
- Also downloads HLS (`.m3u8`) streams.

**Queue and scheduler**
- Add files to a queue; choose how many download at the same time.
- Start the queue at a set time (e.g. 2:00 AM), stop at another time, pick days.
- When done: close the app, sleep, or shut down the PC (with a cancel button).
- Global speed limit and per-file speed limit.

**More than IDM**
- Free and open source, no fake-serial popups.
- Batch add with number patterns: `https://site.com/part[1-20].zip`
- SHA-256 check to make sure a file is not broken.
- Copy a link → RDM asks to download it (clipboard watch). Drag & drop links into the window.
- Search box, categories (Video, Music, Documents, Compressed, Programs...), dark theme, tray icon, start with Windows.

## Add the browser extension (one time)

1. Open `chrome://extensions` (Edge: `edge://extensions`).
2. Turn on **Developer mode**.
3. Click **Load unpacked** and choose the extension folder.
   - Installer users: Start menu → *Rongon's Download Manager* → **Browser extension folder**.
   - Or in the app: **Settings → Browser → Open extension folder**.
4. Pin the RDM icon. Keep RDM running (it can stay in the tray).

## Run from source

```bash
pip install -r requirements.txt
python main.py
```

Tests: `python tests/test_engine.py`

## How it is built

- Python + PySide6 (Qt) for the window.
- `rdm/engine/segmented.py` - multi-part downloader with resume and dynamic splitting.
- `rdm/engine/video.py` - video grabber (yt-dlp + ffmpeg).
- `rdm/bridge.py` - small local server on `127.0.0.1:47800` for the browser extension (web pages can't use it).
- GitHub Actions builds the `.exe`, installer (Inno Setup) and portable zip on every push.
