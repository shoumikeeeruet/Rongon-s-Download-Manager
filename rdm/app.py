import os
import sys
import urllib.request

from . import APP_NAME, BRIDGE_PORT
from .bridge import Bridge
from .config import Settings
from .manager import Manager


def _already_running():
    """If another copy is open, ask it to show its window and return True."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{BRIDGE_PORT}/ping", timeout=1.5) as r:
            if APP_NAME.encode() not in r.read():
                return False
        opener.open(f"http://127.0.0.1:{BRIDGE_PORT}/show", timeout=1.5).close()
        return True
    except OSError:
        return False


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Never send our own localhost traffic through a system proxy.
    os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Rongon.DownloadManager")
        except Exception:  # noqa: BLE001
            pass

    if "--selftest-video" in argv:
        # Used by the build to check the video engine works inside the .exe.
        import json

        i = argv.index("--selftest-video")
        url, out = argv[i + 1], argv[i + 2]
        from .engine import video

        try:
            info = video.fetch_info(url)
            res = {"ok": bool(info.get("heights")), "title": info["title"], "heights": info["heights"],
                   "deno": video.deno_path(), "ffmpeg": video.ffmpeg_dir(), "warnings": info.get("warnings"),
                   "engine": video.engine_opts()}
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": str(e)[:500], "deno": video.deno_path()}
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
        return 0

    bridge = Bridge(BRIDGE_PORT)
    bridge_ok = bridge.start()
    if not bridge_ok and _already_running():
        return 0

    from PySide6.QtWidgets import QApplication

    from .ui.main_window import MainWindow
    from .ui.theme import DARK, LIGHT

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")

    settings = Settings()
    app.setStyleSheet(DARK if settings["dark_theme"] else LIGHT)
    if settings["dark_theme"]:
        from PySide6.QtGui import QColor, QPalette

        pal = QPalette()
        for role, color in ((QPalette.Window, "#15181e"), (QPalette.WindowText, "#e6e9ef"),
                            (QPalette.Base, "#15181e"), (QPalette.AlternateBase, "#181c23"),
                            (QPalette.Text, "#e6e9ef"), (QPalette.Button, "#2a3040"),
                            (QPalette.ButtonText, "#e6e9ef"), (QPalette.Highlight, "#23406a"),
                            (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#1f232c"),
                            (QPalette.ToolTipText, "#e6e9ef"), (QPalette.PlaceholderText, "#7d8595")):
            pal.setColor(role, QColor(color))
        app.setPalette(pal)

    manager = Manager(settings)
    manager.set_speed_limit(settings["speed_limit_kb"])
    win = MainWindow(settings, manager, bridge, bridge_ok)
    if "--tray" in argv or settings["start_minimized"]:
        win.hide()
    else:
        win.show()
    for a in argv:
        if a.startswith(("http://", "https://")):
            win.add_url(a)
            break
    code = app.exec()
    settings.save()
    return code
