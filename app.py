#!/usr/bin/env python3
import gi, json, os, socket, subprocess, sys, threading
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib, Gdk, Gio
from backend import DownloadBackend
from tray import TrayController
from config_mgr import load_cfg, save_cfg, get_category

def fmt_speed(bps):
    val = int(bps)
    return f"{val / 1048576:.1f} MB/s" if val >= 1048576 else f"{val // 1024} KB/s"

class DManWindow(Gtk.ApplicationWindow):
    def __init__(self, app, db, cfg_data):
        super().__init__(application=app, title="GTKDMan")
        self.db, self.cfg_data, self.rows, self.paths, self._notified, self.cat, self.ftype, self._last_clip = db, cfg_data, {}, {}, set(), "All", "All Types", ""
        self.set_default_size(900, 480); self.tray = TrayController(self, db, app); self.connect("close-request", lambda *_: (self.tray._toggle() or True) if self.tray.ind else (self.db.stop_daemon() and False))
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10, margin_start=10, margin_end=10); self.set_child(root)

        bar = Gtk.Box(spacing=6); root.append(bar)
        for lbl, cb in [("Paste Clipboard", self.on_paste), ("Import .txt", self.on_file), ("Save Folder", self.on_folder), ("Pause All", lambda *_: self.db.pause_all()), ("Resume All", lambda *_: self.db.resume_all()), ("Clear Done", self.on_clear), ("Open Folder", lambda *_: os.system(f"xdg-open '{self.db.dl_dir}' &")), ("Update yt-dlp", self.on_update_yt)]:
            b = Gtk.Button(label=lbl); b.connect("clicked", cb); bar.append(b)
        self.dir_lbl = Gtk.Label(label=self.db.dl_dir, hexpand=True, xalign=1); bar.append(self.dir_lbl)

        cfg = Gtk.Box(spacing=8); root.append(cfg)
        self.conn_spin, self.max_spin = Gtk.SpinButton.new_with_range(1, 16, 1), Gtk.SpinButton.new_with_range(1, 10, 1)
        self.conn_spin.set_value(self.cfg_data["max_conn"]); self.max_spin.set_value(self.cfg_data["max_concurrent"])
        self.spd_opts = [("Unlimited", "0"), ("250 KB/s", "250K"), ("500 KB/s", "500K"), ("1 MB/s", "1M"), ("2 MB/s", "2M"), ("5 MB/s", "5M"), ("10 MB/s", "10M")]
        self.spd_drop = Gtk.DropDown.new_from_strings([x[0] for x in self.spd_opts])
        self.spd_drop.set_selected(next((i for i, x in enumerate(self.spd_opts) if x[1] == self.cfg_data["speed_limit"]), 0))
        for w in (self.conn_spin, self.max_spin): w.connect("value-changed", self.apply_cfg)
        self.spd_drop.connect("notify::selected", self.apply_cfg)
        self.sleep_chk, self.shut_chk = Gtk.CheckButton(label="No Sleep"), Gtk.CheckButton(label="Auto Shutdown")
        self.sleep_chk.connect("toggled", lambda b: self.db.set_prevent_sleep(b.get_active()))
        self.shut_chk.connect("toggled", lambda b: setattr(self.db, "auto_shutdown", b.get_active()))
        self.clip_chk = Gtk.CheckButton(label="Watch Clip", tooltip_text="Auto-queue newly copied file URLs")
        self.clip_chk.connect("toggled", lambda b: self._poll_clip(seed_only=True) if b.get_active() else None)
        self.dark_chk = Gtk.CheckButton(label="Dark Mode", active=self.cfg_data["dark_mode"])
        self.dark_chk.connect("toggled", self.on_dark_toggled); self.on_dark_toggled(self.dark_chk)
        for w in [Gtk.Label(label="Conns:"), self.conn_spin, Gtk.Label(label="Max:"), self.max_spin, Gtk.Label(label="Limit:"), self.spd_drop, self.sleep_chk, self.shut_chk, self.clip_chk, self.dark_chk]: cfg.append(w)

        cats_box, self.cat_btns, grp = Gtk.Box(spacing=6), {}, None
        for c in ("All", "Running", "Completed", "Failed"):
            tb = Gtk.ToggleButton(label=c, group=grp, active=(c == "All")); grp = grp or tb
            tb.connect("toggled", lambda b, name=c: setattr(self, "cat", name) if b.get_active() else None)
            self.cat_btns[c] = tb; cats_box.append(tb)
        ft_opts = ["All Types", "Videos", "Audio", "Archives", "Documents", "Programs", "Other"]
        self.ft_drop = Gtk.DropDown.new_from_strings(ft_opts); self.ft_drop.connect("notify::selected", lambda d, _: setattr(self, "ftype", ft_opts[d.get_selected()]))
        cats_box.append(Gtk.Label(label="  Type:", hexpand=True, xalign=1)); cats_box.append(self.ft_drop); root.append(cats_box)

        scroll = Gtk.ScrolledWindow(vexpand=True); self.listbox = Gtk.ListBox(); scroll.set_child(self.listbox); root.append(scroll)
        kc = Gtk.EventControllerKey(); self.add_controller(kc)
        kc.connect("key-pressed", lambda _, k, _hw, s: bool((s & Gdk.ModifierType.CONTROL_MASK) and ((k in (Gdk.KEY_v, Gdk.KEY_V) and not self.on_paste(None)) or (k in (Gdk.KEY_o, Gdk.KEY_O) and not self.on_file(None)) or (k in (Gdk.KEY_l, Gdk.KEY_L) and not self.on_clear(None)))))
        GLib.idle_add(self.refresh_list)
        GLib.idle_add(self.refresh_list); GLib.timeout_add(1000, self.refresh_list)

    def on_dark_toggled(self, btn):
        if s := Gtk.Settings.get_default(): s.set_property("gtk-application-prefer-dark-theme", btn.get_active())
        self.cfg_data["dark_mode"] = btn.get_active(); save_cfg(self.cfg_data)

    def apply_cfg(self, *_):
        c, m, spd = int(self.conn_spin.get_value()), int(self.max_spin.get_value()), self.spd_opts[self.spd_drop.get_selected()][1]
        self.db.update_options(c, m, spd, self.db.dl_dir); self.cfg_data.update({"max_conn": c, "max_concurrent": m, "speed_limit": spd, "dl_dir": self.db.dl_dir}); save_cfg(self.cfg_data)

    def on_update_yt(self, btn):
        btn.set_label("Updating...")
        def _u():
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "-U", "yt-dlp"], capture_output=True)
            if r.returncode != 0: subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "-U", "yt-dlp"], capture_output=True)
            GLib.idle_add(lambda: btn.set_label("Updated ✓"))
        threading.Thread(target=_u, daemon=True).start()

    def on_clear(self, _btn):
        self.db.rpc("aria2.purgeDownloadResult"); jf = os.path.expanduser("~/.config/gtkdman/jobs.json")
        if os.path.exists(jf): json.dump({k: v for k, v in json.load(open(jf)).items() if v.get("status") == "active"}, open(jf, "w"))

    def on_folder(self, _btn): Gtk.FileDialog().select_folder(self, None, lambda d, r: self._set_dir(d.select_folder_finish(r).get_path()))
    def _set_dir(self, path): self.db.dl_dir = path; self.dir_lbl.set_text(path); self.apply_cfg()
    def on_paste(self, _btn):
        def _cb(c, r):
            try:
                if (t := c.read_text_finish(r)) and t.strip().startswith(("http://", "https://")): self.db.add_url(t.strip())
            except Exception: pass
        Gdk.Display.get_default().get_clipboard().read_text_async(None, _cb)
    def on_file(self, _btn): Gtk.FileDialog().open(self, None, lambda d, r: self.db.add_from_file(d.open_finish(r).get_path()))

    def update_taskbar(self, active_cnt, progress):
        import hashlib
        if not hasattr(self, "_bus"):
            try:
                self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                node = Gio.DBusNodeInfo.new_for_xml('<node><interface name="com.canonical.Unity.LauncherEntry"><method name="Query"><arg type="s" direction="out"/><arg type="a{sv}" direction="out"/></method><signal name="Update"><arg type="s"/><arg type="a{sv}"/></signal></interface></node>')
                for did in ("application://gtkdman.desktop", "application://com.gtkdman.app.desktop"):
                    obj_path = f"/com/canonical/unity/launcherentry/{hashlib.md5(did.encode()).hexdigest()}"
                    self._bus.register_object(obj_path, node.interfaces[0], lambda c, s, o, i, m, par, inv, d=did: inv.return_value(GLib.Variant("(sa{sv})", (d, getattr(self, "_uprops", {})))), None, None)
            except Exception:
                self._bus = None
        if not self._bus: return
        self._uprops = {"progress": GLib.Variant("d", float(progress)), "progress-visible": GLib.Variant("b", active_cnt > 0), "count": GLib.Variant("x", int(active_cnt)), "count-visible": GLib.Variant("b", active_cnt > 0)}
        for did in ("application://gtkdman.desktop", "application://com.gtkdman.app.desktop"):
            obj_path = f"/com/canonical/unity/launcherentry/{hashlib.md5(did.encode()).hexdigest()}"
            try: self._bus.emit_signal(None, obj_path, "com.canonical.Unity.LauncherEntry", "Update", GLib.Variant("(sa{sv})", (did, self._uprops)))
            except Exception: pass
    def attach_menu(self, box, gid):
        pop = Gtk.Popover(); mbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6); pop.set_child(mbox); pop.set_parent(box)
        box.connect("destroy", lambda *_: pop.unparent())
        for lbl, fn in [("Open File", lambda: subprocess.Popen(["xdg-open", self.paths.get(gid) or self.db.dl_dir])), ("Open in Folder", lambda: subprocess.Popen(["xdg-open", os.path.dirname(self.paths.get(gid, "")) or self.db.dl_dir])), ("Retry Download", lambda: self.db.retry(gid)), ("Relisten URL", lambda: self.db.arm_relisten(gid)), ("Remove", lambda: self.db.remove(gid))]:
            b = Gtk.Button(label=lbl, has_frame=False); b.connect("clicked", lambda _, f=fn: (pop.popdown(), f())); mbox.append(b)
        def _pop(_g, _n, x, y):
            r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = int(x), int(y), 1, 1; pop.set_pointing_to(r); pop.popup()
        g = Gtk.GestureClick(button=3); g.connect("pressed", _pop); box.add_controller(g)
        g2 = Gtk.GestureClick(button=1); g2.connect("pressed", lambda _g, n, _x, _y: subprocess.Popen(["xdg-open", self.paths.get(gid) or self.db.dl_dir]) if n == 2 else None); box.add_controller(g2)

    def _poll_clip(self, seed_only=False):
        if not self.clip_chk.get_active(): return
        def _got(c, r):
            try:
                t = (c.read_text_finish(r) or "").strip()
                exts = (".mp4", ".mkv", ".webm", ".zip", ".tar.gz", ".7z", ".rar", ".iso", ".deb", ".appimage", ".pdf", ".mp3")
                if t != self._last_clip and t.startswith(("http://", "https://")) and any(t.split("?")[0].lower().endswith(e) for e in exts):
                    self._last_clip = t
                    if not seed_only: self.db.add_url(t)
            except Exception: pass
        Gdk.Display.get_default().get_clipboard().read_text_async(None, _got)

    def refresh_list(self):
        if getattr(self, "_in_refresh", False): return True
        self._in_refresh = True
        try: return self._do_refresh()
        finally: self._in_refresh = False

    def _do_refresh(self):
        self._poll_clip(); seen, cnts, tot_bps, run_fracs = set(), {"All": 0, "Running": 0, "Completed": 0, "Failed": 0}, 0, []
        for it in self.db.get_all():
            gid, status = it["gid"], it["status"]; seen.add(gid); cnts["All"] += 1
            fpath = it["files"][0]["path"]; name = os.path.basename(fpath) or gid; fcat = get_category(name)
            bucket = "Running" if status in ("active", "waiting", "paused") else ("Completed" if status == "complete" else "Failed"); cnts[bucket] += 1
            if it.get("ytdlp"): frac, spd = float(it.get("pct", 0.0)), it.get("spd", status) if status == "active" else status
            else:
                tot, done = int(it.get("totalLength", 0)), int(it.get("completedLength", 0)); frac = (done / tot) if tot > 0 else 0.0
                bps = int(it.get("downloadSpeed", 0)) if status == "active" else 0; tot_bps += bps; spd = fmt_speed(bps) if status == "active" else status
                if status == "complete" and gid not in self._notified:
                    if len(self._notified) > 200: self._notified.clear()
                    self._notified.add(gid); self.db.notify("Download Complete", name)
            if gid not in self.rows:
                box = Gtk.Box(spacing=6); lbl, pbar = Gtk.Label(label=f"[{fcat[:3]}] {name[:24]}", width_chars=30, xalign=0), Gtk.ProgressBar(show_text=True, hexpand=True)
                p_btn = Gtk.Button(label="Pause"); p_btn.connect("clicked", lambda b, g=gid: self.db.resume(g) if b.get_label() == "Resume" else self.db.pause(g))
                r_btn = Gtk.Button(label="↻", tooltip_text="Retry"); r_btn.connect("clicked", lambda _, g=gid: self.db.retry(g))
                x_btn = Gtk.Button(label="X"); x_btn.connect("clicked", lambda _, g=gid: self.db.remove(g))
                for w in (lbl, pbar, p_btn, r_btn, x_btn): box.append(w)
                self.listbox.append(box); self.paths[gid] = fpath; self.attach_menu(box, gid); self.rows[gid] = (box.get_parent(), lbl, pbar, p_btn, r_btn)
            self.paths[gid] = fpath; row_w, lbl, pbar, p_btn, r_btn = self.rows[gid]; lbl.set_label(f"[{fcat[:3]}] {name[:24]}")
            row_w.set_visible((self.cat == "All" or self.cat == bucket) and (self.ftype == "All Types" or self.ftype == fcat))
            ptxt = f"{int(frac*100)}% ({spd})"
            if pbar.get_text() != ptxt:
                pbar.set_fraction(frac); pbar.set_text(ptxt)
            if status in ("active", "paused", "waiting"): run_fracs.append(frac)
            p_btn.set_visible(status in ("active", "paused", "waiting")); p_btn.set_label("Resume" if status == "paused" else "Pause"); r_btn.set_visible(status in ("error", "removed"))
        for gid in list(self.rows.keys()):
            if gid not in seen: self.paths.pop(gid, None); self.listbox.remove(self.rows.pop(gid)[0])
        for k, tb in self.cat_btns.items():
            clbl = f"{k} ({cnts[k]})"
            if tb.get_label() != clbl: tb.set_label(clbl)
        avg_p = (sum(run_fracs) / len(run_fracs)) if run_fracs else 0.0
        self.update_taskbar(cnts["Running"], avg_p)
        self.tray.update(cnts["Running"], int(avg_p * 100), fmt_speed(tot_bps))
        self.set_title(f"GTKDMan — {cnts['Running']} running ({fmt_speed(tot_bps)})" if cnts["Running"] else "GTKDMan")
        self.db.check_auto_shutdown(cnts["Running"])
        return True

def listen_sock(db):
    import time
    recent = {}
    sp = "/tmp/gtkdman.sock"
    if os.path.exists(sp): os.unlink(sp)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); s.bind(sp)
    while True:
        try:
            msg = json.loads(s.recv(65535).decode())
        except Exception: continue
        if msg.get("relisten_only") or os.path.exists("/tmp/gtkdman_relisten.json"):
            if db.apply_relisten(msg["url"], msg.get("cookie_hdr", ""), msg.get("referer", ""), msg.get("cookie_txt", "")): continue
        key = (msg.get("url"), msg.get("filename"), msg.get("fmt_id"))
        if time.monotonic() - recent.get(key, 0) < 3.0: continue
        if len(recent) > 50: recent.clear()
        recent[key] = time.monotonic()
        eng = msg.get("engine") or ("ytdlp" if msg.get("merge") else "aria2")
        if eng == "ffmpeg": db.add_ffmpeg_hls(msg["url"], msg["filename"], msg.get("referer", ""), msg.get("cookie_hdr", ""))
        elif eng == "ytdlp": db.add_ytdlp_merge(msg["url"], msg["fmt_id"], msg["filename"], msg.get("mp3", False), msg.get("cookie_txt", ""))
        else: db.add_url(msg["url"], msg.get("filename"), msg.get("cookie_hdr", ""))

CLI_URLS = [u for u in sys.argv[1:] if u.startswith(("http://", "https://"))]
if CLI_URLS and os.path.exists("/tmp/gtkdman.sock"):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            for u in CLI_URLS: s.sendto(json.dumps({"url": u}).encode(), "/tmp/gtkdman.sock")
        sys.exit(0)
    except Exception: pass

def on_activate(app):
    cfg = load_cfg(); db = DownloadBackend(); db.dl_dir, db.max_conn, db.max_concurrent, db.speed_limit = cfg["dl_dir"], cfg["max_conn"], cfg["max_concurrent"], cfg["speed_limit"]
    db.start_daemon(); threading.Thread(target=listen_sock, args=(db,), daemon=True).start(); DManWindow(app, db, cfg).present()
    for u in CLI_URLS: db.add_url(u)
    CLI_URLS.clear()

GLib.set_prgname("gtkdman"); app = Gtk.Application(application_id="com.gtkdman.app"); app.connect("activate", on_activate); app.run([])
