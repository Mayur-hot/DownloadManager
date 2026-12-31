# DManager — Project Context & Architecture (`CONTEXT.md`)

## 1. Overview
**DManager** (`com.dmanager.app`) is a Linux desktop download manager built with Python 3 and GTK4, paired with a Manifest V3 browser extension (**DManager Video Grabber**). It routes downloads across three specialized engines (`aria2c`, `yt-dlp`, and `ffmpeg`) and supports multi-distro/multi-WM sessions (Ubuntu 22.04+, Arch, Fedora, openSUSE, XFCE, tiling/floating WMs) and `xfce4-terminal` CLI invocation.

---

## 2. Repository Structure & File Roles

### Desktop Application (`<repo_root>/`)
* **`app.py`**: Main GTK4 GUI entry point (`Gtk.Application`).
  * Builds the window, category/file-type filters, speed/connection controls, and clipboard watcher.
  * Emits Unity/D-Bus launcher progress signals (`com.canonical.Unity.LauncherEntry`).
  * Listens on UNIX datagram socket `$XDG_RUNTIME_DIR/dmanager.sock` (fallback `/tmp/dmanager-$UID/dmanager.sock`) for jobs sent by `native_host.py` or CLI arguments (`dmanager <url>`).
* **`backend.py`**: Core `DownloadBackend` engine orchestrator.
  * Manages a local `aria2c` JSON-RPC daemon on `127.0.0.1:6800` (`~/.config/dmanager/aria2.session`).
  * Spawns background threads for `yt-dlp` (video+audio merging or MP3 extraction) and `ffmpeg` (`.m3u8` HLS stream remuxing).
  * Tracks non-aria2 jobs (`yt_*` GIDs) in `~/.config/dmanager/jobs.json` using thread-safe `self._job_lock` and atomic `os.replace` writes.
  * Implements `systemd-inhibit` sleep prevention, `systemctl poweroff` auto-shutdown, and **Relisten** (`dmanager_relisten.json` in `RT_DIR`) to hot-swap expired CDN stream URLs/cookies.
* **`tray.py`**: System tray controller (`TrayController`).
  * Spawns an isolated GTK3 subprocess using `AyatanaAppIndicator3` (fallback `AppIndicator3`) to display live download percentage/speed and handle `Show/Hide`, `Pause All`, `Resume All`, and `Quit` over `stdin`/`stdout` pipes.
* **`config_mgr.py`**: Configuration and file-categorization helpers.
  * Reads/writes `~/.config/dmanager/config.json` (`dl_dir`, `max_conn`, `max_concurrent`, `speed_limit`, `dark_mode`).
  * Maps extensions into `Videos`, `Audio`, `Archives`, `Documents`, `Programs`, or `Other`.
* **`native_host.py`**: Browser Native Messaging host (`com.dmanager.host`).
  * Reads length-prefixed JSON from `stdin` and writes responses to `stdout`.
  * Probes `.m3u8` playlists directly or invokes `yt-dlp -J` to return available resolutions and an MP3 option.
  * Forwards download commands to `$XDG_RUNTIME_DIR/dmanager.sock`.
* **`install.sh`**: Multi-distro setup script (`apt-get`, `pacman`, `dnf`, `zypper`).
  * Dynamically resolves the repository root (`REPO_DIR`), installs system packages (including Ayatana AppIndicator typelibs), upgrades `yt-dlp`, registers `com.dmanager.host.json` for Chromium/Firefox browsers, and installs `.desktop` entries plus `~/.local/bin/dmanager`.

### Browser Extension (`<repo_root>/extension/`)
* **`manifest.json`**: Manifest V3 config (`permissions`: `tabs`, `webRequest`, `nativeMessaging`, `storage`, `alarms`, `cookies`; `host_permissions`: `<all_urls>`). Includes fixed public `key` and `gecko.id` (`dmanager@local.dev`).
* **`background.js`**: Service worker.
  * Sniffs `webRequest.onBeforeRequest` for `.mp4`, `.m3u8`, `.webm`, `.mkv` and matches known video page URLs (`VIDEO_PAGE_RE`).
  * Tracks `isAppRunning` (via `pingHost()`) and `autoPopup` (persisted via `chrome.storage.local.auto_popup`). Suppresses automatic `xdm_float.html` popups when `app.py` is closed or when `auto_popup` is toggled off, while still buffering captured streams in `tabMedia`.
  * Extracts browser cookies (`chrome.cookies.getAll`) into both HTTP `Cookie` headers and Netscape cookie format, and bridges messages to `com.dmanager.host`.
* **`popup.html` & `popup.js`**: Toolbar action popup UI to manually scan the active tab, toggle the **Auto-Popup** setting (`auto_popup`), and trigger downloads.
* **`xdm_float.html` & `xdm_float.js`**: Auto-triggered floating window (`350x300`) that reacts to `chrome.storage.local` (`xdm_target`) changes, probes qualities, and initiates downloads.
