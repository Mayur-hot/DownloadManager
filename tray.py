import subprocess, sys, threading
from gi.repository import GLib

WORKER = """import gi, sys, threading
for ver in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(ver, "0.1")
        AppInd = __import__("gi.repository." + ver, fromlist=[ver])
        break
    except Exception: AppInd = None
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
if not AppInd: sys.exit(1)
ind = AppInd.Indicator.new("dmanager-tray", "folder-download", AppInd.IndicatorCategory.APPLICATION_STATUS)
ind.set_status(AppInd.IndicatorStatus.ACTIVE)
menu = Gtk.Menu()
for lbl, cmd in [("Show / Hide DManager", "toggle"), ("Pause All", "pause"), ("Resume All", "resume"), ("Quit (Pause & Exit)", "quit")]:
    it = Gtk.MenuItem(label=lbl); it.connect("activate", lambda _, c=cmd: print(c, flush=True)); menu.append(it)
menu.show_all(); ind.set_menu(menu)
def _rd():
    for line in sys.stdin:
        t = line.strip()
        GLib.idle_add(lambda v=t: ind.set_label(v, " 100% (99.9 MB/s)"))
    GLib.idle_add(Gtk.main_quit)
threading.Thread(target=_rd, daemon=True).start()
Gtk.main()
"""

class TrayController:
    def __init__(self, win, db, app):
        self.win, self.db, self.app, self._held = win, db, app, False
        self.proc = subprocess.Popen([sys.executable, "-c", WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        threading.Thread(target=self._listen, daemon=True).start()

    @property
    def ind(self):
        return self.proc is not None and self.proc.poll() is None

    def _listen(self):
        for line in self.proc.stdout:
            cmd = line.strip()
            if cmd == "toggle": GLib.idle_add(self._toggle)
            elif cmd == "pause": GLib.idle_add(self.db.pause_all)
            elif cmd == "resume": GLib.idle_add(self.db.resume_all)
            elif cmd == "quit": GLib.idle_add(self.quit_app)

    def _toggle(self):
        if self.win.is_visible():
            if not self._held: self.app.hold(); self._held = True
            self.win.hide()
        else:
            self.win.present()
            if self._held: self.app.release(); self._held = False

    def update(self, active_cnt, pct, speed_str):
        if self.ind:
            try: self.proc.stdin.write((f" {pct}% ({speed_str})" if active_cnt > 0 else " ") + "\n"); self.proc.stdin.flush()
            except Exception: pass

    def quit_app(self, *_):
        if self.proc: self.proc.terminate()
        self.db.stop_daemon()
        if self._held: self.app.release(); self._held = False
        self.app.quit()
