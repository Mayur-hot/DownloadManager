#!/usr/bin/env bash
set -e
echo "=== Installing GTKDMan Dependencies ==="
if command -v apt-get >/dev/null; then
  sudo apt-get update && sudo apt-get install -y python3-gi gir1.2-gtk-4.0 aria2 ffmpeg libnotify-bin python3-pip openssl
elif command -v pacman >/dev/null; then
  sudo pacman -S --needed --noconfirm python-gobject gtk4 aria2 ffmpeg libnotify python-pip openssl
elif command -v dnf >/dev/null; then
  sudo dnf install -y python3-gobject gtk4 aria2 ffmpeg libnotify python3-pip openssl
elif command -v zypper >/dev/null; then
  sudo zypper install -y python3-gobject gtk4 aria2 aria2-devel ffmpeg libnotify-tools python3-pip openssl
fi

python3 -m pip install --user -U yt-dlp 2>/dev/null || python3 -m pip install --user --break-system-packages -U yt-dlp
chmod +x "$HOME/gtkdman/app.py" "$HOME/gtkdman/native_host.py"

python3 - << 'PY'
import base64, hashlib, json, os
man_path = os.path.expanduser("~/gtkdman/extension/manifest.json")
man = json.load(open(man_path))
der = base64.b64decode(man["key"])
ext_id = "".join(chr(ord("a") + int(c, 16)) for c in hashlib.sha256(der).hexdigest()[:32])
host = {"name": "com.gtkdman.host", "description": "GTKDMan", "path": os.path.expanduser("~/gtkdman/native_host.py"), "type": "stdio", "allowed_origins": [f"chrome-extension://{ext_id}/"]}
for sub in ["opera-developer", "opera", "google-chrome", "chromium", "BraveSoftware/Brave-Browser"]:
    d = os.path.expanduser(f"~/.config/{sub}/NativeMessagingHosts")
    os.makedirs(d, exist_ok=True)
    json.dump(host, open(os.path.join(d, "com.gtkdman.host.json"), "w"), indent=2)
print(f"[OK] Registered Native Host for Extension ID: {ext_id}")
PY

mkdir -p "$HOME/.local/share/applications"
cat << DESK > "$HOME/.local/share/applications/com.gtkdman.app.desktop"
[Desktop Entry]
Type=Application
Name=GTKDMan Download Manager
Exec=python3 $HOME/gtkdman/app.py
Icon=folder-download
Terminal=false
Categories=Network;FileTransfer;
StartupWMClass=com.gtkdman.app
DESK
cp "$HOME/.local/share/applications/com.gtkdman.app.desktop" "$HOME/.local/share/applications/gtkdman.desktop"
mkdir -p "$HOME/.local/bin" && ln -sf "$HOME/gtkdman/app.py" "$HOME/.local/bin/gtkdman"
echo "[OK] Installed desktop entries & ~/.local/bin/gtkdman CLI!"
