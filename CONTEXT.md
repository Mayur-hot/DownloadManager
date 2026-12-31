# DManager — Project Context & Architecture (`CONTEXT.md`)

## 1. Overview
**DManager** (`com.dmanager.app`) is a Linux desktop download manager built with Python 3 and GTK4, paired with a Manifest V3 browser extension (**DManager Video Grabber**). It routes downloads across three specialized engines (`aria2c`, `yt-dlp`, and `ffmpeg`) and supports multi-WM sessions (Ubuntu 22.04+, XFCE, tiling/floating WMs) and `xfce4-terminal` CLI invocation.

---

## 2. Repository Structure & File Roles

### Desktop Application (`~/dmanager/`)
* **`app.py`**: Main GTK4 GUI entry point (`Gtk.Application`).
  * Builds the window, category/file-type filters, speed/connection controls, and clipboard watcher.
  * Emits Unity/D-Bus launcher progress signals (`com.canonical.Unity.LauncherEntry`).
  * Listens on UNIX datagram socket `/tmp/dmanager.sock` for jobs sent by `native_host.py` or CLI arguments (`gtkdman <url>`).
* **`backend.py`**: Core `DownloadBackend` engine orchestrator.
  * Manages a local `aria2c` JSON-RPC daemon on `127.0.0.1:6800` (`~/.config/dmanager/aria2.session`).
  * Spawns background threads for `yt-dlp` (video+audio merging or MP3 extraction) and `ffmpeg` (`.m3u8` HLS stream remuxing).
  * Tracks non-aria2 jobs (`yt_*` GIDs) in `~/.config/dmanager/jobs.json`.
  * Implements `systemd-inhibit` sleep prevention, `systemctl poweroff` auto-shutdown, and **Relisten** (`/tmp/dmanager_relisten.json`) to hot-swap expired CDN stream URLs/cookies.
* **`tray.py`**: System tray controller (`TrayController`).
  * Spawns an isolated GTK3 subprocess using `AyatanaAppIndicator3` (fallback `AppIndicator3`) to display live download percentage/speed and handle `Show/Hide`, `Pause All`, `Resume All`, and `Quit` over `stdin`/`stdout` pipes.
* **`config_mgr.py`**: Configuration and file-categorization helpers.
  * Reads/writes `~/.config/dmanager/config.json` (`dl_dir`, `max_conn`, `max_concurrent`, `speed_limit`, `dark_mode`).
  * Maps extensions into `Videos`, `Audio`, `Archives`, `Documents`, `Programs`, or `Other`.
* **`native_host.py`**: Browser Native Messaging host (`com.dmanager.host`).
  * Reads length-prefixed JSON from `stdin` and writes responses to `stdout`.
  * Probes `.m3u8` playlists directly or invokes `yt-dlp -J` to return available resolutions and an MP3 option.
  * Forwards download commands to `/tmp/dmanager.sock`.
* **`install.sh`**: Multi-distro setup script (`apt-get`, `pacman`, `dnf`, `zypper`).
  * Installs system packages, upgrades `yt-dlp` via `pip`, computes the Chromium extension ID from `extension/manifest.json`'s RSA `key`, registers `com.dmanager.host.json` across Chrome/Chromium/Brave/Opera config paths, and installs `.desktop` files plus `~/.local/bin/dmanager`.
* **`README.md`**: Currently a placeholder (`# DownloadManager`).

### Browser Extension (`~/dmanager/extension/`)
* **`manifest.json`**: Manifest V3 config (`permissions`: `tabs`, `webRequest`, `nativeMessaging`, `storage`, `alarms`, `cookies`; `host_permissions`: `<all_urls>`). Includes fixed public `key` for deterministic Chromium ID generation and `gecko.id` (`dmanager@local.dev`).
* **`background.js`**: Service worker.
  * Sniffs `webRequest.onBeforeRequest` for `.mp4`, `.m3u8`, `.webm`, `.mkv` and matches known video page URLs (`VIDEO_PAGE_RE`).
  * Extracts browser cookies (`chrome.cookies.getAll`) into both HTTP `Cookie` headers and Netscape cookie format.
  * Opens/focuses the floating popup (`xdm_float.html`) and bridges messages to `com.dmanager.host`.
* **`popup.html` & `popup.js`**: Toolbar action popup UI to manually scan the active tab and trigger `start_dl`.
* **`xdm_float.html` & `xdm_float.js`**: Auto-triggered floating window (`350x300`) that reacts to `chrome.storage.local` (`xdm_target`) changes, probes qualities, and initiates downloads.

---

## 3. Data & IPC Flow
1. **Detection:** `background.js` captures media requests/tab URLs -> stores target in `chrome.storage.local` -> opens `xdm_float.html` (or user clicks `popup.html`).
2. **Probing:** Popup sends `probe_target`/`get_videos` -> `background.js` attaches live cookies and calls `native_host.py` (`action: "probe"`) -> `native_host.py` parses `.m3u8` or runs `yt-dlp -J` -> returns format list.
3. **Dispatch:** User selects quality -> `background.js` sends `action: "download"` with cookies/referer to `native_host.py` -> forwards JSON over UNIX DGRAM socket `/tmp/dmanager.sock` -> `app.py` (`listen_sock`) routes to `DownloadBackend`.
4. **Execution:** `DownloadBackend` delegates to `aria2c` (RPC `6800`), `yt-dlp`, or `ffmpeg`, saving outputs into `<dl_dir>/<Category>/`.

---

## 4. Known Technical Caveats (Unpatched State)
* **Predictable `/tmp` Paths:** `/tmp/dmanager.sock`, `/tmp/dmanager_cookies.txt`, `/tmp/dmanager_relisten.json`, and `/tmp/dmanager_host.log` currently reside directly in `/tmp` rather than `$XDG_RUNTIME_DIR`.
* **`jobs.json` Concurrency:** `app.py` (`on_clear`) writes directly to `~/.config/dmanager/jobs.json` without acquiring `db._job_lock` or using atomic file replacement (`os.replace`), which can race with `backend.py` worker threads.
* **Shell Execution in `app.py`:** The top toolbar's `"Open Folder"` button uses `os.system(f"xdg-open '{self.db.dl_dir}' &")` instead of `subprocess.Popen(["xdg-open", self.db.dl_dir])`.
* **System Tray Package on Ubuntu 22.04 / Multi-WM:** `install.sh` does not yet explicitly install `gir1.2-ayatanaappindicator3-0.1` (Debian/Ubuntu), `libayatana-appindicator` (Arch/Fedora), or `typelib-1_0-AyatanaAppIndicator3-0_1` (openSUSE), which `tray.py` relies on for system tray icons in XFCE and standalone WMs.
