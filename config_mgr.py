import json, os

CFG_DIR = os.path.expanduser("~/.config/dmanager")
CFG_PATH = os.path.join(CFG_DIR, "config.json")

DEFAULTS = {
    "dl_dir": os.path.expanduser("~/Downloads"),
    "max_conn": 8,
    "max_concurrent": 3,
    "speed_limit": "0",
    "dark_mode": "dark" in os.environ.get("GTK_THEME", "").lower()
}

def load_cfg():
    os.makedirs(CFG_DIR, exist_ok=True)
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                return {**DEFAULTS, **json.load(f)}
        except Exception:
            pass
    return dict(DEFAULTS)

def save_cfg(data):
    os.makedirs(CFG_DIR, exist_ok=True)
    with open(CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

CAT_MAP = {
    "Videos": {".mp4", ".mkv", ".webm", ".avi", ".mov", ".flv", ".m4v"},
    "Audio": {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac"},
    "Archives": {".zip", ".tar", ".gz", ".xz", ".7z", ".rar", ".iso"},
    "Documents": {".pdf", ".epub", ".doc", ".docx", ".txt", ".csv", ".xlsx"},
    "Programs": {".deb", ".rpm", ".appimage", ".sh", ".bin", ".run"}
}

def get_category(filename):
    ext = os.path.splitext((filename or "").split("?")[0])[1].lower()
    for cat, exts in CAT_MAP.items():
        if ext in exts:
            return cat
    return "Other"
