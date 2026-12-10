import os
import queue
import subprocess
import sys
import time

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPainterPath
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMainWindow, QMenu, QMessageBox, QStyle,
                               QStyledItemDelegate, QSystemTrayIcon, QTableView, QToolBar, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import APP_NAME
from ..manager import ACTIVE, DONE, ERROR, PAUSED, QUEUED
from ..scheduler import Scheduler, cancel_shutdown, run_after_action
from ..util import CATCH_EXTS, ext_of, human_eta, human_size, human_speed, looks_like_url, resource_path
from .dialogs import AddDialog, BatchDialog, PropertiesDialog, SchedulerDialog, SettingsDialog

COLS = ["Name", "Size", "Progress", "Speed", "Time left", "Status", "Added"]
STATUS_TXT = {ACTIVE: "Downloading", QUEUED: "In queue", PAUSED: "Paused", DONE: "Completed", ERROR: "Error"}
FILTERS = [
    ("All downloads", None), ("Downloading", "s:" + ACTIVE), ("Unfinished", "unfinished"),
    ("In queue", "s:" + QUEUED), ("Completed", "s:" + DONE),
]
CATS = ["Video", "Music", "Documents", "Compressed", "Programs", "Images", "General"]


class Model(QAbstractTableModel):
    def __init__(self, manager):
        super().__init__()
        self.m = manager
        self.ids = []
        self.filter = None
        self.search = ""

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.ids)

    def columnCount(self, parent=QModelIndex()):
        return len(COLS)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role == Qt.DisplayRole:
            return COLS[s]
        return None

    def item(self, row):
        if 0 <= row < len(self.ids):
            return self.m.items.get(self.ids[row])
        return None

    def _match(self, it):
        f = self.filter
        if self.search and self.search not in it.filename.lower() and self.search not in it.url.lower():
            return False
        if f is None:
            return True
        if f.startswith("s:"):
            return it.status == f[2:]
        if f == "unfinished":
            return it.status != DONE
        if f.startswith("c:"):
            return it.category == f[2:]
        return True

    def refresh(self):
        with self.m.lock:
            ids = [i for i in reversed(self.m.order) if self._match(self.m.items[i])]
        if ids != self.ids:
            self.beginResetModel()
            self.ids = ids
            self.endResetModel()
            return True
        if ids:
            self.dataChanged.emit(self.index(0, 0), self.index(len(ids) - 1, len(COLS) - 1))
        return False

    def data(self, idx, role=Qt.DisplayRole):
        it = self.item(idx.row())
        if it is None:
            return None
        c = idx.column()
        if role == Qt.DisplayRole:
            if c == 0:
                return it.filename
            if c == 1:
                return human_size(it.size) if it.size > 0 else ("" if it.kind == "video" else "Unknown")
            if c == 2:
                return it.progress
            if c == 3:
                return human_speed(it.speed) if it.status == ACTIVE else ""
            if c == 4:
                return human_eta(it.eta) if it.status == ACTIVE else ""
            if c == 5:
                if it.status == ACTIVE:
                    if it.status_text:
                        return it.status_text
                    return f"Downloading ({it.conns} parts)" if it.conns > 1 else "Downloading"
                if it.status == ERROR:
                    return "Error: " + it.error
                return STATUS_TXT.get(it.status, it.status)
            if c == 6:
                return time.strftime("%d %b %Y, %I:%M %p", time.localtime(it.added))
        if role == Qt.ToolTipRole:
            if c == 5 and it.error:
                return it.error
            if c == 0:
                return f"{it.filename}\n{it.url}"
        if role == Qt.ForegroundRole and c == 5:
            return {DONE: QColor("#4cd07d"), ERROR: QColor("#ff6b6b"), ACTIVE: QColor("#5ab4ff"),
                    QUEUED: QColor("#e0b84c")}.get(it.status)
        if role == Qt.UserRole:
            return it
        return None


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, p, opt, idx):
        it = idx.data(Qt.UserRole)
        self.initStyleOption(opt, idx)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawPrimitive(QStyle.PE_PanelItemViewItem, opt, p, opt.widget)
        if it is None:
            return
        pct = it.progress
        r = opt.rect.adjusted(6, opt.rect.height() // 2 - 7, -6, -(opt.rect.height() // 2 - 7))
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(r, 4, 4)
        p.fillPath(path, QColor("#2a3040"))
        if pct > 0:
            w = max(8, int(r.width() * pct / 100))
            fill = QPainterPath()
            fill.addRoundedRect(QRect(r.x(), r.y(), w, r.height()), 4, 4)
            color = {DONE: "#2fae66", ERROR: "#d9534f", PAUSED: "#7d8595", QUEUED: "#b8902f"}.get(it.status, "#1f8ef1")
            p.fillPath(fill, QColor(color))
        p.setPen(QColor("white"))
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.drawText(r, Qt.AlignCenter, f"{pct:.1f}%" if it.size > 0 or it.status == DONE else "")
        p.restore()

    def sizeHint(self, opt, idx):
        return QSize(140, 30)


def open_path(path):
    if not path or not os.path.exists(path):
        return False
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    return True


def show_in_folder(path, folder):
    if sys.platform == "win32" and path and os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder or os.path.dirname(path)))


class MainWindow(QMainWindow):
    def __init__(self, settings, manager, bridge, bridge_ok):
        super().__init__()
        self.settings = settings
        self.m = manager
        self.bridge = bridge
        self.bridge_ok = bridge_ok
        self.scheduler = Scheduler(settings, manager)
        self.events = queue.Queue()
        self._quitting = False
        self._last_clip = ""
        self._dialogs = []
        self.m.on_finished = lambda it: self.events.put(("done", it))
        self.m.on_queue_empty = lambda: self.events.put(("queue_empty", None))

        self.setWindowTitle(APP_NAME)
        self.icon = QIcon(resource_path("assets", "icon.ico"))
        self.setWindowIcon(self.icon)
        self.resize(1180, 680)

        self._build_toolbar()
        self._build_body()
        self._build_status()
        self._build_tray()

        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._sched_timer = QTimer(self, interval=15000)
        self._sched_timer.timeout.connect(self._sched_tick)
        self._sched_timer.start()
        QApplication.clipboard().dataChanged.connect(self._clipboard)
        self._tick()

    # ---------- building ----------
    def _act(self, text, slot, shortcut=None, tip=None):
        a = QAction(text, self)
        a.triggered.connect(slot)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setToolTip(tip)
        return a

    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(tb)
        self.a_add = self._act("＋  Add URL", self.add_url, "Ctrl+N", "Add a download link or video page")
        self.a_batch = self._act("☰  Add many", self.add_batch, "Ctrl+B")
        self.a_resume = self._act("▶  Resume", self.resume_sel, "Ctrl+R")
        self.a_pause = self._act("❚❚  Pause", self.pause_sel, "Ctrl+P")
        self.a_delete = self._act("✕  Delete", lambda: self.delete_sel(False), "Del")
        self.a_qstart = self._act("⏵  Start queue", self.m.start_queue)
        self.a_qstop = self._act("⏹  Stop queue", self.m.stop_queue)
        self.a_sched = self._act("⏰  Scheduler", self.open_scheduler)
        self.a_settings = self._act("⚙  Settings", self.open_settings, "Ctrl+,")
        for a in (self.a_add, self.a_batch, None, self.a_resume, self.a_pause, self.a_delete, None,
                  self.a_qstart, self.a_qstop, self.a_sched, None, self.a_settings):
            if a is None:
                tb.addSeparator()
            else:
                tb.addAction(a)
        self.addAction(self._act("Pause all", self.m.pause_all, "Ctrl+Shift+P"))
        self.addAction(self._act("Resume all", self.m.resume_all, "Ctrl+Shift+R"))

    def _build_body(self):
        self.side = QTreeWidget()
        self.side.setObjectName("side")
        self.side.setHeaderHidden(True)
        self.side.setIndentation(12)
        self.side.setFixedWidth(200)
        self.side_items = []
        for label, key in FILTERS:
            it = QTreeWidgetItem([label])
            it.setData(0, Qt.UserRole, key)
            self.side.addTopLevelItem(it)
            self.side_items.append((it, label, key))
        cat_root = QTreeWidgetItem(["Categories"])
        cat_root.setFlags(Qt.ItemIsEnabled)
        f = cat_root.font(0)
        f.setBold(True)
        cat_root.setFont(0, f)
        self.side.addTopLevelItem(cat_root)
        for c in CATS:
            it = QTreeWidgetItem([c])
            it.setData(0, Qt.UserRole, "c:" + c)
            cat_root.addChild(it)
            self.side_items.append((it, c, "c:" + c))
        cat_root.setExpanded(True)
        self.side.setCurrentItem(self.side.topLevelItem(0))
        self.side.currentItemChanged.connect(self._filter_changed)

        self.model = Model(self.m)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setItemDelegateForColumn(2, ProgressDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setWordWrap(False)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setHighlightSections(False)
        for col, w in ((1, 95), (2, 150), (3, 95), (4, 85), (5, 190), (6, 160)):
            h.setSectionResizeMode(col, QHeaderView.Interactive)
            self.table.setColumnWidth(col, w)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.doubleClicked.connect(self._double)
        self.table.setAcceptDrops(True)
        self.setAcceptDrops(True)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search downloads...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search)
        self.search.setMaximumWidth(320)
        top = QHBoxLayout()
        top.setContentsMargins(10, 8, 10, 6)
        self.title_lbl = QLabel("All downloads")
        self.title_lbl.setObjectName("title")
        top.addWidget(self.title_lbl)
        top.addStretch(1)
        top.addWidget(self.search)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addLayout(top)
        rl.addWidget(self.table)

        central = QWidget()
        central.setObjectName("central")
        cl = QHBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.side)
        cl.addWidget(right, 1)
        self.setCentralWidget(central)

    def _build_status(self):
        sb = self.statusBar()
        self.st_speed = QLabel()
        self.st_count = QLabel()
        self.st_queue = QLabel()
        self.st_bridge = QLabel("Browser: connected" if self.bridge_ok else "Browser: port busy")
        self.limit_box = QComboBox()
        self.limit_box.setToolTip("Total speed limit")
        for kb, label in ((0, "No speed limit"), (128, "128 KB/s"), (256, "256 KB/s"), (512, "512 KB/s"),
                          (1024, "1 MB/s"), (2048, "2 MB/s"), (5120, "5 MB/s"), (10240, "10 MB/s")):
            self.limit_box.addItem(label, kb)
        cur = self.settings["speed_limit_kb"]
        i = self.limit_box.findData(cur)
        if i < 0:
            self.limit_box.addItem(f"{cur} KB/s", cur)
            i = self.limit_box.count() - 1
        self.limit_box.setCurrentIndex(i)
        self.limit_box.currentIndexChanged.connect(self._limit_changed)
        sb.addWidget(self.st_speed)
        sb.addWidget(self.st_count)
        sb.addWidget(self.st_queue)
        sb.addPermanentWidget(self.st_bridge)
        sb.addPermanentWidget(self.limit_box)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction("Open", self.show_window)
        menu.addAction("Add URL...", self.add_url)
        menu.addSeparator()
        menu.addAction("Pause all", self.m.pause_all)
        menu.addAction("Resume all", self.m.resume_all)
        menu.addSeparator()
        menu.addAction("Exit", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self.show_window() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    # ---------- periodic ----------
    def _tick(self):
        self.m.tick()
        self.model.refresh()
        total = self.m.total_speed()
        with self.m.lock:
            active = sum(1 for it in self.m.items.values() if it.status == ACTIVE)
            queued = sum(1 for it in self.m.items.values() if it.status == QUEUED)
            counts = {}
            for it in self.m.items.values():
                counts[it.status] = counts.get(it.status, 0) + 1
                counts["c:" + it.category] = counts.get("c:" + it.category, 0) + 1
                if it.status != DONE:
                    counts["unfinished"] = counts.get("unfinished", 0) + 1
            n_all = len(self.m.items)
        self.st_speed.setText(f"↓ {human_speed(total) or '0 B/s'}")
        self.st_count.setText(f"{active} downloading")
        self.st_queue.setText(f"{queued} in queue" + (" (running)" if self.m.queue_running else ""))
        for it, label, key in self.side_items:
            n = n_all if key is None else counts.get(key[2:] if key.startswith("s:") else key, 0)
            it.setText(0, f"{label}  ({n})" if n else label)
        self.tray.setToolTip(f"{APP_NAME}\n{active} downloading  {human_speed(total)}")
        self._process_events()
        self._process_bridge()

    def _sched_tick(self):
        action = self.scheduler.tick()
        if action == "start":
            self._notify("Scheduler", "The download queue has started.")
        elif action == "stop":
            self._notify("Scheduler", "The download queue has stopped.")

    def _process_events(self):
        while True:
            try:
                kind, it = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == "done" and self.settings["notify_done"]:
                self._notify("Download complete", it.filename)
            elif kind == "queue_empty":
                self._after_queue()

    def _after_queue(self):
        action = self.settings["scheduler"].get("after_done", "none")
        if action == "none":
            return
        if action == "exit":
            self.quit_app()
            return
        run_after_action(action)
        if action == "shutdown":
            box = QMessageBox(QMessageBox.Warning, APP_NAME,
                              "All downloads are done.\nThe PC will shut down in 60 seconds.",
                              QMessageBox.Cancel, self)
            box.button(QMessageBox.Cancel).setText("Cancel shutdown")
            box.buttonClicked.connect(lambda _b: cancel_shutdown())
            self.show_window()
            box.show()
            self._dialogs.append(box)

    def _process_bridge(self):
        while True:
            try:
                d = self.bridge.inbox.get_nowait()
            except queue.Empty:
                return
            if d.get("action") == "show":
                self.show_window()
                continue
            headers = {}
            if d.get("cookies"):
                headers["Cookie"] = d["cookies"]
            if d.get("referrer"):
                headers["Referer"] = d["referrer"]
            if d.get("useragent"):
                headers["User-Agent"] = d["useragent"]
            quality = d.get("quality") or ""
            if not self.settings["show_add_dialog"] and d["kind"] == "video" and quality:
                # Quality was already chosen on the video's button: start straight away.
                self.m.add(d["url"], filename="Video", kind="video", headers=headers, start=True,
                           video_quality=quality)
                self._notify("Video download started", d["url"])
            elif self.settings["show_add_dialog"] or d["kind"] == "video":
                dlg = AddDialog(self, self.m, d["url"], d.get("filename", ""), headers, kind=d["kind"],
                                size=d.get("size", -1), quality=quality)
                dlg.setAttribute(Qt.WA_DeleteOnClose)
                dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
                dlg.show()
                dlg.raise_()
                dlg.activateWindow()
            else:
                self.m.add(d["url"], filename=d.get("filename") or "", headers=headers, start=True)
                self._notify("Download started", d.get("filename") or d["url"])

    def _clipboard(self):
        if not self.settings["clipboard_watch"]:
            return
        text = QApplication.clipboard().text().strip()
        if text == self._last_clip or not looks_like_url(text):
            return
        self._last_clip = text
        if ext_of(text.split("?")[0]) in CATCH_EXTS:
            self.add_url(text)

    def _notify(self, title, text):
        if self.tray.isVisible():
            self.tray.showMessage(title, text, self.icon, 4000)

    # ---------- actions ----------
    def selected(self):
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [it for it in (self.model.item(r) for r in rows) if it]

    def add_url(self, url=""):
        if not isinstance(url, str) or not url:
            clip = QApplication.clipboard().text().strip()
            url = clip if looks_like_url(clip) else ""
        dlg = AddDialog(self, self.m, url)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        self.show_window()
        dlg.show()

    def add_batch(self):
        BatchDialog(self, self.m).exec()

    def resume_sel(self):
        for it in self.selected():
            if it.status in (PAUSED, ERROR, QUEUED):
                self.m.start(it.id)

    def pause_sel(self):
        for it in self.selected():
            self.m.pause(it.id)

    def delete_sel(self, with_file):
        items = self.selected()
        if not items:
            return
        msg = f"Remove {len(items)} download(s) from the list?"
        if with_file:
            msg = f"Delete {len(items)} download(s) AND the files from your disk?"
        if QMessageBox.question(self, APP_NAME, msg) != QMessageBox.Yes:
            return
        for it in items:
            self.m.remove(it.id, delete_file=with_file)

    def open_scheduler(self):
        SchedulerDialog(self, self.settings, self.m).exec()

    def open_settings(self, tab=0):
        SettingsDialog(self, self.settings, self.m, self.bridge_ok, tab if isinstance(tab, int) else 0).exec()
        i = self.limit_box.findData(self.settings["speed_limit_kb"])
        if i >= 0:
            self.limit_box.blockSignals(True)
            self.limit_box.setCurrentIndex(i)
            self.limit_box.blockSignals(False)

    def _limit_changed(self):
        self.m.set_speed_limit(self.limit_box.currentData())
        self.settings.save()

    def _filter_changed(self, cur, _prev=None):
        if cur is None or cur.data(0, Qt.UserRole) is None and cur.text(0).startswith("Categories"):
            return
        self.model.filter = cur.data(0, Qt.UserRole)
        self.title_lbl.setText(cur.text(0).split("  (")[0])
        self.model.refresh()

    def _search(self, text):
        self.model.search = text.strip().lower()
        self.model.refresh()

    def _double(self, idx):
        it = self.model.item(idx.row())
        if not it:
            return
        if it.status == DONE:
            if not open_path(it.path):
                QMessageBox.information(self, APP_NAME, "The file was moved or deleted.")
        else:
            PropertiesDialog(self, it).exec()

    def _menu(self, pos):
        items = self.selected()
        if not items:
            return
        it = items[0]
        menu = QMenu(self)
        if it.status == DONE:
            menu.addAction("Open file", lambda: open_path(it.path))
        menu.addAction("Open folder", lambda: show_in_folder(it.path, it.folder))
        menu.addSeparator()
        if any(i.status in (PAUSED, ERROR, QUEUED) for i in items):
            menu.addAction("Resume / Start now", self.resume_sel)
        if any(i.status in (ACTIVE, QUEUED) for i in items):
            menu.addAction("Pause", self.pause_sel)
        if any(i.status in (PAUSED, ERROR) for i in items):
            menu.addAction("Add to queue", lambda: [self.m.enqueue(i.id) for i in items])
        if it.status in (DONE, ERROR):
            menu.addAction("Download again", lambda: [self.m.redownload(i.id) for i in items])
        menu.addSeparator()
        menu.addAction("Copy link", lambda: QApplication.clipboard().setText("\n".join(i.url for i in items)))
        menu.addAction("Info / check file", lambda: PropertiesDialog(self, it).exec())
        menu.addSeparator()
        menu.addAction("Remove from list", lambda: self.delete_sel(False))
        menu.addAction("Delete with file", lambda: self.delete_sel(True))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # ---------- drag & drop links ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasText() or e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        url = md.urls()[0].toString() if md.hasUrls() else md.text().strip()
        if looks_like_url(url):
            self.add_url(url)

    # ---------- window / exit ----------
    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if not self._quitting and self.settings["minimize_to_tray"] and self.tray.isVisible():
            e.ignore()
            self.hide()
            if not getattr(self, "_told", False):
                self._told = True
                self._notify(APP_NAME, "Still running in the tray. Right-click the icon to exit.")
            return
        self._quitting = True
        self.m.shutdown()
        self.bridge.stop()
        self.tray.hide()
        e.accept()
        QApplication.quit()

    def quit_app(self):
        self._quitting = True
        self.close()
