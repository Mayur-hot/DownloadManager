# DManager

A lightweight Linux desktop download manager built with **Python 3 + GTK4**, powered by **aria2c**, **yt-dlp**, and **ffmpeg**, with a Manifest V3 browser extension (**DManager Video Grabber**).

## Features
* **Multi-Engine Routing:** Multi-connection direct downloads via `aria2c`, adaptive video+audio merging/MP3 extraction via `yt-dlp`, and HLS `.m3u8` stream remuxing via `ffmpeg`.
* **Browser Integration:** Auto-detects video pages and direct/HLS media streams with live session cookie forwarding.
* **Relisten Recovery:** Hot-swaps expired CDN stream URLs and cookies without losing progress.
* **Multi-WM & Tray Support:** Works across Ubuntu 22.04+, XFCE, and standalone window managers via an isolated Ayatana AppIndicator tray worker.

## Installation
```bash
git clone https://github.com
cd DownloadManager
./install.sh
```

## Browser Extension Setup
* **Chromium / Chrome / Brave / Opera / Vivaldi:** Open `chrome://extensions`, enable **Developer mode**, and click **Load unpacked** -> select the `extension/` folder.
* **Firefox:** Open `about:debugging#/runtime/this-firefox`, click **Load Temporary Add-on**, and select `extension/manifest.json`.

## Usage
* Launch from your application menu (**DManager Download Manager**) or via terminal (`xfce4-terminal`):
  ```bash
  dmanager
  dmanager "https://example.com"
  ```
