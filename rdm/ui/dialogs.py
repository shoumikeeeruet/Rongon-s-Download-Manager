import hashlib
import os
import sys
import threading

from PySide6.QtCore import QObject, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QSpinBox, QTabWidget, QTimeEdit, QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl

from ..engine import video
from ..engine.segmented import probe
from ..scheduler import DAYS
from ..util import (CATCH_EXTS, category_for, ext_of, human_size, looks_like_url, resource_path,
                    safe_filename)


class _Async(QObject):
    done = Signal(object, object)   # result, error


def run_async(fn, callback, *args):
    """Run fn(*args) in a thread, then call callback(result, error) on the UI thread."""
    a = _Async()
    a.done.connect(callback)
    a._keep = a

    def work():
        try:
            res, err = fn(*args), None
        except Exception as e:  # noqa: BLE001
            res, err = None, e
        a.done.emit(res, err)

    threading.Thread(target=work, daemon=True).start()
    return a


def _row(*widgets):
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        if isinstance(w, int):
            h.addStretch(w)
        else:
            h.addWidget(w)
    return h


class AddDialog(QDialog):
    """Add one download. Detects by itself if the link is a file or a video page."""

    def __init__(self, parent, manager, url="", filename="", headers=None, kind=None, size=-1, quality=""):
        super().__init__(parent)
        self.manager = manager
        self.settings = manager.settings
        self.headers = headers or {}
        self.forced_kind = kind
        self.info = {}
        self.kind = "file"
        self._job = None
        self._seq = 0
        self.setWindowTitle("Add download")
        self.setMinimumWidth(560)

        self.url = QLineEdit(url)
        self.url.setPlaceholderText("Paste a download link or a video page link (YouTube, Facebook...)")
        self.state = QLabel("")
        self.state.setObjectName("hint")
        self.state.setWordWrap(True)
        self.name = QLineEdit(filename)
        self.folder = QLineEdit()
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        self.size_lbl = QLabel(human_size(size) if size and size > 0 else "-")
        self.conns = QSpinBox()
        self.conns.setRange(1, 32)
        self.conns.setValue(int(self.settings["connections"]))
        self.limit = QSpinBox()
        self.limit.setRange(0, 1_000_000)
        self.limit.setSuffix(" KB/s")
        self.limit.setSpecialValueText("No limit")
        self.quality = QComboBox()
        for key, label in video.QUALITIES:
            self.quality.addItem(label, key)
        idx = self.quality.findData(quality or self.settings["video_quality"])
        self.quality.setCurrentIndex(max(0, idx))
        self.quality_lbl = QLabel("Quality")

        form = QFormLayout()
        form.addRow("Link", self.url)
        form.addRow("", self.state)
        form.addRow("File name", self.name)
        form.addRow("Save to", _row(self.folder, browse))
        form.addRow("Size", self.size_lbl)
        form.addRow(self.quality_lbl, self.quality)
        form.addRow("Parts (connections)", self.conns)
        form.addRow("Speed limit", self.limit)

        self.now_btn = QPushButton("Download now")
        self.now_btn.setObjectName("primary")
        self.queue_btn = QPushButton("Add to queue")
        cancel = QPushButton("Cancel")
        self.now_btn.clicked.connect(lambda: self._accept(start=True))
        self.queue_btn.clicked.connect(lambda: self._accept(start=False))
        cancel.clicked.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addSpacing(6)
        lay.addLayout(_row(1, cancel, self.queue_btn, self.now_btn))

        self._timer = QTimer(self, singleShot=True, interval=500)
        self._timer.timeout.connect(self._check)
        self.url.textChanged.connect(lambda: self._timer.start())
        self.quality.currentIndexChanged.connect(self._quality_changed)
        self._set_kind("video" if kind == "video" else "file")
        if url:
            self._check()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save to", self.folder.text() or self.settings["download_dir"])
        if d:
            self.folder.setText(d)
            self._folder_locked = True

    def _set_kind(self, kind):
        self.kind = kind
        is_video = kind == "video"
        self.quality.setVisible(is_video)
        self.quality_lbl.setVisible(is_video)
        self.conns.setEnabled(not is_video)
        if not getattr(self, "_folder_locked", False):
            if is_video:
                cat = "Music" if self.quality.currentData() == "audio" else "Video"
                base = self.settings["download_dir"]
                self.folder.setText(os.path.join(base, cat) if self.settings["use_category_folders"] else base)
            else:
                self.folder.setText(self.manager.target_folder(self.name.text() or "x"))

    def _quality_changed(self):
        if self.kind == "video":
            self._set_kind("video")

    def _check(self):
        url = self.url.text().strip()
        if not looks_like_url(url):
            self.state.setText("Enter a link that starts with http:// or https://")
            return
        self._seq += 1
        seq = self._seq
        self.state.setText("Checking the link...")
        self.now_btn.setEnabled(False)
        self.queue_btn.setEnabled(False)
        ua = self.settings["user_agent"]
        forced = self.forced_kind

        def detect(url):
            if forced != "file" and (forced == "video" or video.is_supported_site(url)):
                return "video", video.fetch_info(url, self.headers)
            info = probe(url, ua, self.headers)
            if info["content_type"] == "text/html" and ext_of(info["filename"]) not in CATCH_EXTS and forced != "file":
                try:
                    return "video", video.fetch_info(url, self.headers)
                except Exception:  # noqa: BLE001
                    pass
            return "file", info

        self._job = run_async(detect, lambda res, err: self._detected(seq, res, err), url)

    def _detected(self, seq, res, err):
        if seq != self._seq:
            return
        self.now_btn.setEnabled(True)
        self.queue_btn.setEnabled(True)
        if err:
            msg = video.friendly_error(str(err).replace("ERROR: ", ""))
            self.state.setText("Could not check the link: " + msg[:200] + "\nYou can still try to download it.")
            if not self.name.text() and self.kind != "video":
                from ..util import filename_from_url
                self.name.setText(filename_from_url(self.url.text().strip()))
            elif self.kind == "video" and not self.name.text():
                self.name.setText("Video")
            self._set_kind(self.kind)
            return
        kind, info = res
        self.info = info
        if kind == "video":
            self.state.setText(f"Video found on {info.get('extractor') or 'this page'}")
            self.name.setText(safe_filename(info["title"]))
            self.size_lbl.setText(human_size(info["size"]) if info.get("size", -1) > 0 else "Depends on quality")
            # Offer only the qualities the video has.
            heights = info.get("heights") or []
            if heights:
                top = heights[0]
                for i in range(self.quality.count()):
                    k = self.quality.itemData(i)
                    ok = k in ("best", "audio") or int(k) <= top
                    self.quality.model().item(i).setEnabled(ok)
            if info.get("error"):
                self.state.setText("Video found, but: " + info["error"][:220]
                                   + "\nYou can still try - the app will retry with your browser sign-in.")
            if not video.ffmpeg_dir():
                self.state.setText(self.state.text() + "  (ffmpeg not found: best single-file quality will be used)")
        else:
            res_txt = "Resume supported" if info["resumable"] else "This server can't resume (1 connection)"
            self.state.setText(f"File - {res_txt}")
            if not self.name.text() or self.forced_kind is None:
                self.name.setText(info["filename"])
            self.size_lbl.setText(human_size(info["size"]))
        self._set_kind(kind)

    def _accept(self, start):
        url = self.url.text().strip()
        if not looks_like_url(url):
            self.state.setText("Please enter a valid link.")
            return
        name = safe_filename(self.name.text().strip() or "download")
        folder = self.folder.text().strip() or self.settings["download_dir"]
        if self.kind == "video":
            self.manager.add(url, filename=name, folder=folder, kind="video", headers=self.headers,
                             start=start, queue=not start, video_quality=self.quality.currentData(),
                             speed_limit_kb=self.limit.value())
        else:
            info = self.info if self.info.get("final_url") else {}
            self.manager.add(url, filename=name, folder=folder, kind="file", headers=self.headers,
                             start=start, queue=not start, size=info.get("size", -1),
                             resumable=info.get("resumable", False), probed=bool(info),
                             connections=self.conns.value(), speed_limit_kb=self.limit.value())
        self.accept()


class BatchDialog(QDialog):
    def __init__(self, parent, manager):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("Add many links")
        self.setMinimumSize(560, 380)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste links here, one per line.\n\nTip: use [1-20] for numbered files, e.g.\nhttps://site.com/part[1-20].zip")
        hint = QLabel("All links will be added to the queue.")
        hint.setObjectName("hint")
        self.start = QCheckBox("Start the queue now")
        self.start.setChecked(True)
        ok = QPushButton("Add")
        ok.setObjectName("primary")
        cancel = QPushButton("Cancel")
        ok.clicked.connect(self._add)
        cancel.clicked.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.text)
        lay.addWidget(hint)
        lay.addLayout(_row(self.start, 1, cancel, ok))

    @staticmethod
    def expand(lines):
        import re

        out = []
        for line in lines:
            line = line.strip()
            m = re.search(r"\[(\d+)-(\d+)\]", line)
            if m:
                a, b = m.group(1), m.group(2)
                width = len(a) if a.startswith("0") else 0
                for n in range(int(a), int(b) + 1):
                    out.append(line[: m.start()] + str(n).zfill(width) + line[m.end():])
            elif line:
                out.append(line)
        return [u for u in out if looks_like_url(u)]

    def _add(self):
        from ..util import filename_from_url

        urls = self.expand(self.text.toPlainText().splitlines())
        for u in urls:
            self.manager.add(u, filename=filename_from_url(u), start=False, queue=True)
        if self.start.isChecked() and urls:
            self.manager.start_queue()
        self.accept()


class SchedulerDialog(QDialog):
    def __init__(self, parent, settings, manager):
        super().__init__(parent)
        self.settings = settings
        self.manager = manager
        c = settings["scheduler"]
        self.setWindowTitle("Scheduler")
        self.setMinimumWidth(440)
        self.enabled = QCheckBox("Start the queue automatically at a set time")
        self.enabled.setChecked(c.get("enabled", False))
        self.start = QTimeEdit(QTime.fromString(c.get("start_time") or "02:00", "HH:mm"))
        self.start.setDisplayFormat("hh:mm AP")
        self.use_stop = QCheckBox("Stop at")
        self.use_stop.setChecked(bool(c.get("stop_time")))
        self.stop = QTimeEdit(QTime.fromString(c.get("stop_time") or "08:00", "HH:mm"))
        self.stop.setDisplayFormat("hh:mm AP")
        days = QGridLayout()
        self.days = []
        for i, d in enumerate(DAYS):
            cb = QCheckBox(d)
            cb.setChecked(i in c.get("days", []))
            self.days.append(cb)
            days.addWidget(cb, 0, i)
        self.after = QComboBox()
        for key, label in (("none", "Do nothing"), ("exit", "Close the app"), ("sleep", "Put PC to sleep"),
                           ("shutdown", "Shut down PC")):
            self.after.addItem(label, key)
        self.after.setCurrentIndex(max(0, self.after.findData(c.get("after_done", "none"))))

        g = QGroupBox("Time")
        f = QFormLayout(g)
        f.addRow("Start at", self.start)
        f.addRow(self.use_stop, self.stop)
        f.addRow("Days", days)
        g2 = QGroupBox("When all queued downloads are done")
        f2 = QFormLayout(g2)
        f2.addRow("Then", self.after)
        hint = QLabel("Tip: keep the app open (it can stay in the tray). Downloads you add with\n"
                      "'Add to queue' will run at the start time.")
        hint.setObjectName("hint")
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.enabled)
        lay.addWidget(g)
        lay.addWidget(g2)
        lay.addWidget(hint)
        lay.addWidget(bb)

    def _save(self):
        self.settings["scheduler"] = {
            "enabled": self.enabled.isChecked(),
            "start_time": self.start.time().toString("HH:mm"),
            "stop_time": self.stop.time().toString("HH:mm") if self.use_stop.isChecked() else "",
            "days": [i for i, cb in enumerate(self.days) if cb.isChecked()],
            "after_done": self.after.currentData(),
        }
        self.settings.save()
        self.accept()


def _autostart_get():
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            winreg.QueryValueEx(k, "RongonsDM")
            return True
    except OSError:
        return False


def _autostart_set(on):
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                        winreg.KEY_SET_VALUE) as k:
        if on:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}" --tray'
            else:
                cmd = f'"{sys.executable}" -m rdm --tray'
            winreg.SetValueEx(k, "RongonsDM", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, "RongonsDM")
            except OSError:
                pass


class SettingsDialog(QDialog):
    def __init__(self, parent, settings, manager, bridge_ok=True, tab=0):
        super().__init__(parent)
        self.settings = settings
        self.manager = manager
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        tabs = QTabWidget()

        # General
        g = QWidget()
        f = QFormLayout(g)
        self.folder = QLineEdit(settings["download_dir"])
        b = QPushButton("Browse...")
        b.clicked.connect(self._browse)
        self.cats = QCheckBox("Sort into folders by type (Video, Music, Documents...)")
        self.cats.setChecked(settings["use_category_folders"])
        self.conns = QSpinBox()
        self.conns.setRange(1, 32)
        self.conns.setValue(settings["connections"])
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 10)
        self.parallel.setValue(settings["max_parallel"])
        self.limit = QSpinBox()
        self.limit.setRange(0, 1_000_000)
        self.limit.setSuffix(" KB/s")
        self.limit.setSpecialValueText("No limit")
        self.limit.setValue(settings["speed_limit_kb"])
        self.retries = QSpinBox()
        self.retries.setRange(0, 100)
        self.retries.setValue(settings["retries"])
        self.clip = QCheckBox("Catch download links I copy (clipboard)")
        self.clip.setChecked(settings["clipboard_watch"])
        self.ask = QCheckBox("Show the add window for downloads from the browser")
        self.ask.setChecked(settings["show_add_dialog"])
        self.tray = QCheckBox("Keep running in the tray when I close the window")
        self.tray.setChecked(settings["minimize_to_tray"])
        self.notify = QCheckBox("Show a message when a download finishes")
        self.notify.setChecked(settings["notify_done"])
        self.dark = QCheckBox("Dark theme (restart to apply)")
        self.dark.setChecked(settings["dark_theme"])
        self.autostart = QCheckBox("Start with Windows")
        self.autostart.setChecked(_autostart_get())
        self.autostart.setEnabled(sys.platform == "win32")
        f.addRow("Download folder", _row(self.folder, b))
        f.addRow("", self.cats)
        f.addRow("Parts per file", self.conns)
        f.addRow("Files at the same time", self.parallel)
        f.addRow("Total speed limit", self.limit)
        f.addRow("Retries on error", self.retries)
        f.addRow("", self.clip)
        f.addRow("", self.ask)
        f.addRow("", self.tray)
        f.addRow("", self.notify)
        f.addRow("", self.dark)
        f.addRow("", self.autostart)
        tabs.addTab(g, "General")

        # Browser
        bw = QWidget()
        bl = QVBoxLayout(bw)
        ext = resource_path("extension")
        state = "running" if bridge_ok else "NOT running (port busy)"
        t = QLabel(
            f"<b>Browser connection:</b> {state} on port 47800<br><br>"
            "<b>Add the extension to Chrome / Edge / Brave (one time):</b><br>"
            "1. Open <code>chrome://extensions</code> (Edge: <code>edge://extensions</code>).<br>"
            "2. Turn on <b>Developer mode</b> (top-right / left side).<br>"
            "3. Click <b>Load unpacked</b> and choose this folder:<br>"
            f"<code>{ext}</code><br>"
            "4. Pin the RDM icon. Done! Downloads now come to this app,<br>"
            "and you can right-click a link or a video page to send it here.")
        t.setTextFormat(Qt.RichText)
        t.setWordWrap(True)
        t.setTextInteractionFlags(Qt.TextSelectableByMouse)
        open_btn = QPushButton("Open extension folder")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(ext)))
        bl.addWidget(t)
        bl.addLayout(_row(open_btn, 1))
        bl.addStretch(1)
        tabs.addTab(bw, "Browser")

        # Video
        vw = QWidget()
        vf = QFormLayout(vw)
        self.quality = QComboBox()
        for key, label in video.QUALITIES:
            self.quality.addItem(label, key)
        self.quality.setCurrentIndex(max(0, self.quality.findData(settings["video_quality"])))
        ff = video.ffmpeg_dir()
        js = video.deno_path()
        try:
            import yt_dlp
            ver = yt_dlp.version.__version__
        except Exception:  # noqa: BLE001
            ver = "missing"
        info = QLabel(f"Video engine: yt-dlp {ver}<br>ffmpeg: {'found' if ff else 'not found (needed for best quality and MP3)'}"
                      f"<br>YouTube helper (Deno): {'found' if js else 'not found - YouTube may fail'}")
        info.setObjectName("hint")
        vf.addRow("Default quality", self.quality)
        vf.addRow("", info)
        tabs.addTab(vw, "Video")

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(bb)
        tabs.setCurrentIndex(tab)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Download folder", self.folder.text())
        if d:
            self.folder.setText(d)

    def _save(self):
        s = self.settings
        s["download_dir"] = self.folder.text().strip() or s["download_dir"]
        s["use_category_folders"] = self.cats.isChecked()
        s["connections"] = self.conns.value()
        s["max_parallel"] = self.parallel.value()
        s["retries"] = self.retries.value()
        s["clipboard_watch"] = self.clip.isChecked()
        s["show_add_dialog"] = self.ask.isChecked()
        s["minimize_to_tray"] = self.tray.isChecked()
        s["notify_done"] = self.notify.isChecked()
        s["dark_theme"] = self.dark.isChecked()
        s["video_quality"] = self.quality.currentData()
        self.manager.set_speed_limit(self.limit.value())
        try:
            _autostart_set(self.autostart.isChecked())
        except OSError:
            pass
        s.save()
        self.manager.pump()
        self.accept()


class PropertiesDialog(QDialog):
    def __init__(self, parent, item):
        super().__init__(parent)
        self.item = item
        self.setWindowTitle("Download info")
        self.setMinimumWidth(560)
        f = QFormLayout()
        for label, value in (
            ("File", item.filename),
            ("Link", item.url),
            ("Saved to", item.path or item.folder),
            ("Size", human_size(item.size)),
            ("Type", "Video / audio" if item.kind == "video" else category_for(item.filename)),
            ("Resume", "Yes" if item.resumable or item.kind == "video" else "No"),
            ("Status", item.status + (f" - {item.error}" if item.error else "")),
        ):
            e = QLineEdit(str(value))
            e.setReadOnly(True)
            f.addRow(label, e)
        self.hash = QLineEdit()
        self.hash.setReadOnly(True)
        self.hash.setPlaceholderText("Click 'Check SHA-256' to make sure the file is not broken")
        hb = QPushButton("Check SHA-256")
        hb.setEnabled(bool(item.path) and os.path.exists(item.path or ""))
        hb.clicked.connect(self._hash)
        f.addRow("SHA-256", _row(self.hash, hb))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(bb)

    def _hash(self):
        self.hash.setText("Working...")
        path = self.item.path

        def calc(p):
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for block in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(block)
            return h.hexdigest()

        self._job = run_async(calc, lambda r, e: self.hash.setText(r if r else f"Error: {e}"), path)
