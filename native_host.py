#!/usr/bin/env python3
import json, os, re, socket, struct, subprocess, sys, time, urllib.parse, urllib.request

RT_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/dmanager-{os.getuid()}"
os.makedirs(RT_DIR, mode=0o700, exist_ok=True)
LOG = os.path.join(RT_DIR, "dmanager_host.log")
COOKIE_FILE = os.path.join(RT_DIR, "dmanager_cookies.txt")
SOCK_PATH = os.path.join(RT_DIR, "dmanager.sock")

def log(msg):
    mode = "w" if os.path.exists(LOG) and os.path.getsize(LOG) > 65536 else "a"
    with open(LOG, mode) as f: f.write(str(msg) + "\n")

def is_app_running():
    if subprocess.run(["pgrep", "-f", "app.py"], capture_output=True).returncode != 0:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", 6800)) == 0

def read_msg():
    raw = sys.stdin.buffer.read(4)
    return json.loads(sys.stdin.buffer.read(struct.unpack("@I", raw)[0]).decode()) if raw else None

def send_msg(data):
    enc = json.dumps(data).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("@I", len(enc)) + enc)
    sys.stdout.buffer.flush()

def parse_m3u8_local(m3u8_url, seen, unique, cookie_hdr=""):
    try:
        hdrs = {"User-Agent": "Mozilla/5.0"}
        if cookie_hdr: hdrs["Cookie"] = cookie_hdr
        body = urllib.request.urlopen(urllib.request.Request(m3u8_url, headers=hdrs), timeout=4).read().decode("utf-8", "ignore")
    except Exception: return
    ts = int(time.time())
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
            m = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
            w, h = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            tag = f"{w}x{h} ({h}p)" if h else f"HLS Stream #{len(unique)+1}"
            if tag not in seen:
                seen.add(tag)
                unique.append({"label": f"{tag} [HLS/ffmpeg]", "url": urllib.parse.urljoin(m3u8_url, lines[i + 1]), "engine": "ffmpeg", "filename": f"video_{ts}_{h or 'hls'}p.mp4"})
    if not unique and body.count("#EXTINF") >= 5:
        unique.append({"label": "Stream [HLS/ffmpeg]", "url": m3u8_url, "engine": "ffmpeg", "filename": f"video_{ts}.mp4"})

def probe_ytdlp(page_url, seen, unique):
    yt_bin = "/usr/local/bin/yt-dlp" if os.path.exists("/usr/local/bin/yt-dlp") else "yt-dlp"
    ck = ["--cookies", COOKIE_FILE] if os.path.exists(COOKIE_FILE) else []
    try:
        res = subprocess.run([yt_bin, "-J", "--no-playlist", "--no-warnings", *ck, page_url], capture_output=True, text=True, timeout=12)
    except Exception: return
    if res.returncode != 0 or not res.stdout: return
    info = json.loads(res.stdout)
    title = "".join(c for c in info.get("title", "") if c.isalnum() or c in " _-")[:32].strip() or f"video_{int(time.time())}"
    for f in sorted(info.get("formats", []), key=lambda x: x.get("height") or 0, reverse=True):
        w, h = f.get("width") or 0, f.get("height") or 0
        if f.get("vcodec") != "none" and h:
            tag = f"{w}x{h} ({h}p)" if w else f"{h}p"
            if tag not in seen:
                seen.add(tag); has_a = f.get("acodec") != "none"
                unique.append({"label": f"{tag} [yt-dlp]", "url": f["url"] if has_a else page_url, "fmt_id": f["format_id"], "engine": "ytdlp" if not has_a else "aria2", "filename": f"{title}_{h}p.mp4"})

def main():
    while (msg := read_msg()) is not None:
        if not is_app_running(): send_msg({"app_running": False, "formats": []}); continue
        act = msg.get("action")
        if act == "ping": send_msg({"app_running": True})
        elif act == "probe":
            if msg.get("cookie_txt"): open(COOKIE_FILE, "w").write(msg["cookie_txt"]); os.chmod(COOKIE_FILE, 0o600)
            seen, unique = set(), []
            for u in (msg.get("m3u8_urls") or [])[:2]: parse_m3u8_local(u, seen, unique, msg.get("cookie_hdr", ""))
            if not unique and msg.get("url", "").startswith("http"): probe_ytdlp(msg["url"], seen, unique)
            if unique and msg.get("url", "").startswith("http"):
                unique.append({"label": "🎵 Audio Only [mp3]", "url": msg["url"], "fmt_id": "bestaudio/best", "engine": "ytdlp", "mp3": True, "filename": f"audio_{int(time.time())}.mp3"})
            send_msg({"app_running": True, "formats": unique[:10]})
        elif act == "download":
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s: s.sendto(json.dumps(msg).encode(), SOCK_PATH)
            send_msg({"app_running": True, "status": "started"})

if __name__ == "__main__":
    main()
