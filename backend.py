from config_mgr import get_category
import http.client, json, os, re, signal, socket, subprocess, threading, time

RT_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/dmanager-{os.getuid()}"
os.makedirs(RT_DIR, mode=0o700, exist_ok=True)
SOCK_PATH = os.path.join(RT_DIR, "dmanager.sock")
RELISTEN_FILE = os.path.join(RT_DIR, "dmanager_relisten.json")
COOKIE_FILE = os.path.join(RT_DIR, "dmanager_cookies.txt")
RT_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/dmanager-{os.getuid()}"
os.makedirs(RT_DIR, mode=0o700, exist_ok=True)
SOCK_PATH = os.path.join(RT_DIR, "dmanager.sock")
RELISTEN_FILE = os.path.join(RT_DIR, "dmanager_relisten.json")
COOKIE_FILE = os.path.join(RT_DIR, "dmanager_cookies.txt")
JOBS_FILE = os.path.expanduser("~/.config/dmanager/jobs.json")
SESS_FILE = os.path.expanduser("~/.config/dmanager/aria2.session")
PROG_RE = re.compile(r"PROG:\s*([0-9.]+)%?\|(.*)")

class DownloadBackend:
    def __init__(self):
        self.proc = None
        self.inhibit_proc = None
        self.auto_shutdown = False
        self.dl_dir = os.path.expanduser("~/Downloads")
        self.max_conn = 8
        self.max_concurrent = 3
        self.speed_limit = "0"
        self._job_lock = threading.Lock()
        self._last_flush = {}
        self._http = None
        self._rpc_lock = threading.Lock()
        self._clean_stale_jobs()

    def _write_jobs(self, jobs):
        os.makedirs(os.path.dirname(JOBS_FILE), exist_ok=True)
        tmp = f"{JOBS_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(jobs, f)
        os.replace(tmp, JOBS_FILE)

    def clear_done(self):
        self.rpc("aria2.purgeDownloadResult")
        with self._job_lock:
            if os.path.exists(JOBS_FILE):
                try:
                    jobs = json.load(open(JOBS_FILE, encoding="utf-8"))
                    self._write_jobs({k: v for k, v in jobs.items() if v.get("status") in ("active", "paused", "waiting")})
                except Exception:
                    pass

    def _write_jobs(self, jobs):
        os.makedirs(os.path.dirname(JOBS_FILE), exist_ok=True)
        tmp = f"{JOBS_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(jobs, f)
        os.replace(tmp, JOBS_FILE)

    def clear_done(self):
        self.rpc("aria2.purgeDownloadResult")
        with self._job_lock:
            if os.path.exists(JOBS_FILE):
                try:
                    jobs = json.load(open(JOBS_FILE, encoding="utf-8"))
                    self._write_jobs({k: v for k, v in jobs.items() if v.get("status") in ("active", "paused", "waiting")})
                except Exception:
                    pass

    def _clean_stale_jobs(self):
        if not os.path.exists(JOBS_FILE): return
        try:
            jobs = json.load(open(JOBS_FILE))
            for v in jobs.values():
                if v.get("status") in ("active", "paused"):
                    v["status"], v["spd"] = "paused", "paused"
            self._write_jobs(jobs)
        except Exception: pass

    def is_running(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            return s.connect_ex(("127.0.0.1", 6800)) == 0

    def start_daemon(self):
        if self.is_running(): return
        os.makedirs(os.path.dirname(SESS_FILE), exist_ok=True)
        if not os.path.exists(SESS_FILE): open(SESS_FILE, "w").close()
        cmd = ["aria2c", "--enable-rpc", "--rpc-listen-port=6800", f"--input-file={SESS_FILE}", f"--save-session={SESS_FILE}", "--save-session-interval=10", f"--dir={self.dl_dir}", f"--max-connection-per-server={self.max_conn}", f"--split={self.max_conn}", f"--max-concurrent-downloads={self.max_concurrent}", f"--max-overall-download-limit={self.speed_limit}", "--continue=true", "--quiet=true"]
        self.proc = subprocess.Popen(cmd)

    def rpc(self, method, params=None):
        payload = json.dumps({"jsonrpc": "2.0", "id": "1", "method": method, "params": params or []}).encode()
        with self._rpc_lock:
            for _ in (0, 1):
                try:
                    if not self._http: self._http = http.client.HTTPConnection("127.0.0.1", 6800, timeout=0.5)
                    self._http.request("POST", "/jsonrpc", body=payload, headers={"Content-Type": "application/json"})
                    return json.loads(self._http.getresponse().read().decode()).get("result")
                except Exception:
                    self._http = None
        return None

    def notify(self, title, body):
        try:
            subprocess.Popen(["notify-send", "-a", "DManager", title, body])
        except Exception:
            try:
                from gi.repository import Gio, GLib
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                    GLib.Variant("(susssasa{sv}i)", ("DManager", 0, "folder-download", title, body, [], {}, 4000)), None, Gio.DBusCallFlags.NONE, 1000, None)
            except Exception: pass

    def _cat_dir(self, name):
        sub = os.path.join(self.dl_dir, get_category(name))
        os.makedirs(sub, exist_ok=True)
        return sub

    def arm_relisten(self, gid):
        with open(RELISTEN_FILE, "w") as f:
            json.dump({"gid": gid}, f)
        self.notify("Relisten Armed", "Refresh or play the video in your browser to resume.")

    def apply_relisten(self, new_url, cookie_hdr="", referer="", cookie_txt=""):
        if not os.path.exists(RELISTEN_FILE):
            return False
        try:
            gid = json.load(open(RELISTEN_FILE)).get("gid")
            os.unlink(RELISTEN_FILE)
        except Exception:
            return False
        if not gid: return False
        if str(gid).startswith("yt_"):
            with self._job_lock:
                jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
                name = os.path.basename(jobs.get(gid, {}).get("files", [{}])[0].get("path", "video.mp4"))
                jobs.pop(gid, None)
                self._write_jobs(jobs)
            if ".m3u8" in new_url: self.add_ffmpeg_hls(new_url, name, referer, cookie_hdr)
            else: self.add_url(new_url, name, cookie_hdr)
            return True
        info = self.rpc("aria2.tellStatus", [gid, ["status", "files", "dir"]])
        if info and info.get("status") in ("error", "removed"):
            fpath = info["files"][0].get("path", "")
            fname = os.path.basename(fpath) or None
            fdir = info.get("dir") or self.dl_dir
            self.rpc("aria2.removeDownloadResult", [gid])
            opts = {"dir": fdir, "max-connection-per-server": str(self.max_conn), "split": str(self.max_conn), "continue": "true"}
            if fname: opts["out"] = fname
            if cookie_hdr: opts["header"] = [f"Cookie: {cookie_hdr}"]
            self.rpc("aria2.addUri", [[new_url.strip()], opts])
        else:
            old_uris = [u["uri"] for u in info["files"][0].get("uris", [])] if info else []
            if cookie_hdr: self.rpc("aria2.changeOption", [gid, {"header": [f"Cookie: {cookie_hdr}"]}])
            self.rpc("aria2.changeUri", [gid, 1, old_uris, [new_url.strip()]])
            self.rpc("aria2.unpause", [gid])
        self.notify("Link Refreshed", "Resuming download from saved bytes!")
        return True

    def _already_done(self, out_path, out_name):
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0 and not os.path.exists(out_path + ".aria2"):
            jid = f"yt_{int(time.time()*1000)}"
            self._save_job(jid, out_name, "complete", 1.0, "already downloaded", None, {"skip": True})
            return True
        return False

    def add_url(self, url, out_name=None, cookie_hdr="", force=False):
        self.start_daemon()
        guess = out_name or os.path.basename(url.split("?")[0])
        cdir = self._cat_dir(guess)
        if guess and not force and self._already_done(os.path.join(cdir, guess), guess):
            return None
        opts = {"dir": cdir, "max-connection-per-server": str(self.max_conn), "split": str(self.max_conn)}
        if out_name: opts["out"] = out_name
        if cookie_hdr: opts["header"] = [f"Cookie: {cookie_hdr}"]
        return self.rpc("aria2.addUri", [[url.strip()], opts])

    def _save_job(self, jid, name, status, pct=0.0, spd="0 KB/s", pid=None, meta=None):
        now = time.monotonic()
        if status == "active" and meta is None and now - self._last_flush.get(jid, 0) < 0.5:
            return
        self._last_flush[jid] = now
        with self._job_lock:
            os.makedirs(os.path.dirname(JOBS_FILE), exist_ok=True)
            try: jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
            except Exception: jobs = {}
            old = jobs.get(jid, {})
            jobs[jid] = {"gid": jid, "status": status, "pct": pct, "spd": spd, "pid": pid or old.get("pid"), "files": [{"path": os.path.join(self._cat_dir(name), name)}], "ytdlp": True, "meta": meta or old.get("meta", {})}
            self._write_jobs(jobs)
        if status == "complete" and old.get("status") != "complete":
            self.notify("Download Complete", name)

    def retry(self, gid):
        if str(gid).startswith("yt_"):
            with self._job_lock:
                jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
                job = jobs.get(gid)
            m = (job or {}).get("meta", {})
            if not m.get("url"):
                self.arm_relisten(gid)
                return None
            with self._job_lock:
                jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
                jobs.pop(gid, None)
                self._write_jobs(jobs)
            if m.get("engine") == "ffmpeg": return self.add_ffmpeg_hls(m["url"], m["name"], m.get("referer", ""), force=True)
            return self.add_ytdlp_merge(m["url"], m.get("fmt_id", "best"), m["name"], m.get("is_mp3", False), force=True)
        info = self.rpc("aria2.tellStatus", [gid, ["files", "dir"]])
        if not info: return None
        uris = [u["uri"] for u in info["files"][0].get("uris", [])]
        fname = os.path.basename(info["files"][0].get("path", "")) or None
        fdir = info.get("dir") or self.dl_dir
        self.rpc("aria2.removeDownloadResult", [gid])
        if uris:
            opts = {"dir": fdir, "max-connection-per-server": str(self.max_conn), "split": str(self.max_conn), "continue": "true"}
            if fname: opts["out"] = fname
            return self.rpc("aria2.addUri", [uris, opts])

    def add_ffmpeg_hls(self, m3u8_url, out_name, referer="", cookie_hdr="", force=False):
        out_path = os.path.join(self._cat_dir(out_name), out_name)
        if not force and self._already_done(out_path, out_name): return None
        jid = f"yt_{int(time.time()*1000)}"
        def _worker():
            hdrs = "User-Agent: Mozilla/5.0\r\n" + (f"Referer: {referer}\r\n" if referer else "") + (f"Cookie: {cookie_hdr}\r\n" if cookie_hdr else "")
            rr = ["-readrate", "1.0"] if self.speed_limit not in ("0", "", None) else []
            cmd = ["ffmpeg", "-y", *rr, "-headers", hdrs, "-i", m3u8_url, "-c", "copy", "-bsf:a", "aac_adtstoasc", out_path]
            p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self._save_job(jid, out_name, "active", 0.1, "0.0 MB", p.pid, {"engine": "ffmpeg", "url": m3u8_url, "name": out_name, "referer": referer})
            while p.poll() is None:
                time.sleep(1)
                mb = (os.path.getsize(out_path) / 1048576) if os.path.exists(out_path) else 0.0
                self._save_job(jid, out_name, "active", min(0.95, 0.1 + mb / 500.0), f"{mb:.1f} MB", p.pid)
            self._save_job(jid, out_name, "complete" if p.returncode == 0 else "error", 1.0 if p.returncode == 0 else 0.0, "done" if p.returncode == 0 else "ffmpeg err", p.pid)
        threading.Thread(target=_worker, daemon=True).start()
        return jid

    def add_ytdlp_merge(self, page_url, format_id, out_name, is_mp3=False, cookie_txt="", force=False):
        out_path = os.path.join(self._cat_dir(out_name), out_name)
        if not force and self._already_done(out_path, out_name): return None
        jid = f"yt_{int(time.time()*1000)}"
        self._save_job(jid, out_name, "active", 0.02, "connecting...", None, {"engine": "ytdlp", "url": page_url, "fmt_id": format_id, "name": out_name, "is_mp3": is_mp3})
        def _run():
            yt_bin = "/usr/local/bin/yt-dlp" if os.path.exists("/usr/local/bin/yt-dlp") else "yt-dlp"
            if cookie_txt:
                with open(COOKIE_FILE, "w") as cf: cf.write(cookie_txt)
                os.chmod(COOKIE_FILE, 0o600)
            ck = ["--cookies", COOKIE_FILE] if os.path.exists(COOKIE_FILE) else []
            lim = [*ck, "--limit-rate", self.speed_limit] if self.speed_limit not in ("0", "", None) else ck
            tpl = "download:%(progress._percent_str)s|%(progress._speed_str)s"
            cmd = [yt_bin, "--newline", "--progress-template", tpl, *lim, "-x", "--audio-format", "mp3", "-o", out_path, page_url] if is_mp3 else [yt_bin, "--newline", "--progress-template", tpl, *lim, "-f", f"{format_id}+bestaudio/best", "--merge-output-format", "mp4", "-N", str(self.max_conn), "-o", out_path, page_url]
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
            self._save_job(jid, out_name, "active", 0.05, "starting...", p.pid)
            stage = 0
            for line in p.stdout:
                if "[download] Destination:" in line:
                    stage += 1
                elif line.startswith("download:"):
                    parts = line.strip().split(":", 1)[1].split("|")
                    try:
                        raw = float(parts[0].replace("%", "").strip()) / 100.0
                        pct = raw if is_mp3 else ((raw * 0.80) if stage <= 1 else (0.80 + raw * 0.15))
                        self._save_job(jid, out_name, "active", min(0.95, pct), parts[1].strip(), p.pid)
                    except Exception: pass
                elif "[Merger]" in line or "[ExtractAudio]" in line:
                    self._save_job(jid, out_name, "active", 0.96, "merging...", p.pid)
            p.wait()
            self._save_job(jid, out_name, "complete" if p.returncode == 0 else "error", 1.0 if p.returncode == 0 else 0.0, "done" if p.returncode == 0 else "failed")
        threading.Thread(target=_run, daemon=True).start()
        return jid

    def add_from_file(self, filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("http"): self.add_url(line.strip())

    def _sig_yt(self, gid, sig, new_status):
        with self._job_lock:
            try: jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
            except Exception: jobs = {}
            if gid not in jobs: return
            pid = jobs[gid].get("pid")
            try:
                if not pid: raise ProcessLookupError()
                os.killpg(os.getpgid(pid), sig)
                jobs[gid]["status"] = new_status
                self._write_jobs(jobs)
                return
            except Exception:
                pass
        if new_status == "active":
            self.retry(gid)

    def pause_all(self):
        self.rpc("aria2.pauseAll")
        jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
        for gid, j in list(jobs.items()):
            if j.get("status") == "active": self.pause(gid)

    def resume_all(self):
        self.rpc("aria2.unpauseAll")
        jobs = json.load(open(JOBS_FILE)) if os.path.exists(JOBS_FILE) else {}
        for gid, j in list(jobs.items()):
            if j.get("status") == "paused": self.resume(gid)

    def pause(self, gid): return self._sig_yt(gid, signal.SIGSTOP, "paused") if str(gid).startswith("yt_") else self.rpc("aria2.pause", [gid])
    def resume(self, gid): return self._sig_yt(gid, signal.SIGCONT, "active") if str(gid).startswith("yt_") else self.rpc("aria2.unpause", [gid])
    def remove(self, gid):
        if str(gid).startswith("yt_") and os.path.exists(JOBS_FILE):
            jobs = json.load(open(JOBS_FILE))
            if gid in jobs and jobs[gid].get("pid"):
                try: os.killpg(os.getpgid(jobs[gid]["pid"]), signal.SIGKILL)
                except Exception: pass
            jobs.pop(gid, None)
            self._write_jobs(jobs)
        return self.rpc("aria2.forceRemove", [gid])

    def update_options(self, max_conn, max_concurrent, speed_limit="0", dl_dir=None):
        self.max_conn, self.max_concurrent, self.speed_limit = int(max_conn), int(max_concurrent), speed_limit
        if dl_dir: self.dl_dir = dl_dir
        self.rpc("aria2.changeGlobalOption", [{"max-concurrent-downloads": str(self.max_concurrent), "max-overall-download-limit": str(self.speed_limit), "dir": self.dl_dir}])

    def get_all(self):
        with self._job_lock:
            try: yt_jobs = list(json.load(open(JOBS_FILE)).values()) if os.path.exists(JOBS_FILE) else []
            except Exception: yt_jobs = []
        calls = [{"methodName": "aria2.tellActive"}, {"methodName": "aria2.tellWaiting", "params": [0, 50]}, {"methodName": "aria2.tellStopped", "params": [0, 50]}]
        res = self.rpc("system.multicall", [calls]) or []
        aria_items = [it for sub in res if isinstance(sub, list) for grp in sub if isinstance(grp, list) for it in grp]
        return yt_jobs + aria_items

    def set_prevent_sleep(self, enable):
        if enable and not self.inhibit_proc: self.inhibit_proc = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=DManager", "--why=Downloading", "sleep", "infinity"])
        elif not enable and self.inhibit_proc: self.inhibit_proc.terminate(); self.inhibit_proc = None

    def check_auto_shutdown(self, active_count):
        if self.auto_shutdown and active_count == 0:
            self.set_prevent_sleep(False)
            subprocess.run(["systemctl", "poweroff"], check=False)

    def stop_daemon(self):
        if getattr(self, "_stopped", False): return
        self._stopped = True
        self.set_prevent_sleep(False)
        self.rpc("aria2.pauseAll")
        self.rpc("aria2.saveSession")
        with self._job_lock:
            if os.path.exists(JOBS_FILE):
                try:
                    jobs = json.load(open(JOBS_FILE))
                    for v in jobs.values():
                        if v.get("status") == "active":
                            v["status"], v["spd"] = "paused", "paused"
                            if v.get("pid"):
                                try: os.killpg(os.getpgid(v["pid"]), signal.SIGKILL)
                                except Exception: pass
                    self._write_jobs(jobs)
                except Exception: pass
        self.rpc("aria2.shutdown")
        if self.proc:
            try: self.proc.wait(timeout=2)
            except Exception: self.proc.kill()
        if os.path.exists(SOCK_PATH):
            try: os.unlink(SOCK_PATH)
            except Exception: pass
