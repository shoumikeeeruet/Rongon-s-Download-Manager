"""Keeps the list of downloads, runs them, saves them to disk."""
import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field

from .config import data_dir
from .engine.limiter import RateLimiter
from .engine.segmented import SegmentedDownload
from .engine.video import VideoDownload
from .util import category_for, unique_path

ACTIVE = "downloading"
QUEUED = "queued"
PAUSED = "paused"
DONE = "completed"
ERROR = "error"


@dataclass
class Item:
    url: str
    filename: str = ""
    folder: str = ""
    kind: str = "file"                 # file / video
    size: int = -1
    status: str = PAUSED
    resumable: bool = False
    probed: bool = False
    segments: list = field(default_factory=list)
    headers: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    path: str = ""
    category: str = "General"
    added: float = field(default_factory=time.time)
    finished: float = 0
    error: str = ""
    video_quality: str = "best"
    connections: int = 0               # 0 = use setting
    speed_limit_kb: int = 0            # per file, 0 = none
    downloaded: int = 0
    # runtime only (not saved)
    speed: float = 0
    status_text: str = ""
    conns: int = 0

    RUNTIME = ("speed", "status_text", "conns")

    def to_dict(self):
        d = asdict(self)
        for k in self.RUNTIME:
            d.pop(k, None)
        return d

    @classmethod
    def from_dict(cls, d):
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    @property
    def progress(self):
        if self.status == DONE:
            return 100.0
        if self.size and self.size > 0:
            return min(100.0, self.downloaded * 100.0 / self.size)
        return 0.0

    @property
    def eta(self):
        if self.speed > 0 and self.size > 0:
            return (self.size - self.downloaded) / self.speed
        return None


class Manager:
    def __init__(self, settings, db_path=None):
        self.settings = settings
        self.db_path = db_path or os.path.join(data_dir(), "downloads.json")
        self.items = {}                  # id -> Item (keeps insertion order)
        self.order = []
        self.jobs = {}                   # id -> (engine, thread)
        self.lock = threading.RLock()
        self.global_limiter = RateLimiter(settings["speed_limit_kb"] * 1024)
        self.item_limiters = {}
        self.queue_running = False
        self.on_finished = None          # callback(item) from worker thread
        self.on_queue_empty = None       # callback() when the queue finished
        self._speed_samples = {}
        self._dirty = False
        self._last_save = 0
        self.load()

    # ---------- storage ----------
    def load(self):
        try:
            with open(self.db_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        for d in data.get("items", []):
            try:
                it = Item.from_dict(d)
            except TypeError:
                continue
            if it.status == ACTIVE:
                it.status = PAUSED       # app closed while downloading
            self.items[it.id] = it
            self.order.append(it.id)

    def save(self, force=False):
        now = time.time()
        if not force and not self._dirty and now - self._last_save < 5:
            return
        with self.lock:
            out = []
            for iid in self.order:
                it = self.items[iid]
                d = it.to_dict()
                job = self.jobs.get(iid)
                if job and isinstance(job[0], SegmentedDownload):
                    d["segments"] = job[0].snapshot()
                out.append(d)
        tmp = self.db_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "items": out}, f)
            os.replace(tmp, self.db_path)
        except OSError:
            pass
        self._dirty = False
        self._last_save = now

    # ---------- adding ----------
    def target_folder(self, filename):
        base = self.settings["download_dir"]
        if self.settings["use_category_folders"]:
            return os.path.join(base, category_for(filename))
        return base

    def add(self, url, filename="", folder="", kind="file", headers=None, start=True,
            queue=False, size=-1, resumable=False, probed=False, video_quality="best",
            connections=0, speed_limit_kb=0):
        it = Item(url=url, filename=filename, kind=kind, headers=headers or {},
                  size=size, resumable=resumable, probed=probed,
                  video_quality=video_quality, connections=connections,
                  speed_limit_kb=speed_limit_kb)
        if kind == "video":
            it.category = "Music" if video_quality == "audio" else "Video"
            it.folder = folder or (os.path.join(self.settings["download_dir"], it.category)
                                   if self.settings["use_category_folders"] else self.settings["download_dir"])
            it.filename = filename or "Video"
        else:
            it.filename = filename or "download"
            it.category = category_for(it.filename)
            it.folder = folder or self.target_folder(it.filename)
            it.path = unique_path(os.path.join(it.folder, it.filename))
            it.filename = os.path.basename(it.path)
        with self.lock:
            self.items[it.id] = it
            self.order.append(it.id)
            self._dirty = True
        if start:
            self.start(it.id)
        elif queue:
            it.status = QUEUED
            self.pump()
        self.save(force=True)
        return it

    # ---------- control ----------
    def start(self, iid):
        with self.lock:
            it = self.items.get(iid)
            if not it or iid in self.jobs or it.status == DONE:
                return
            it.status = ACTIVE
            it.error = ""
            it.status_text = "Connecting..."
            s = self.settings
            if it.kind == "video":
                limit = (it.speed_limit_kb or s["speed_limit_kb"]) * 1024
                eng = VideoDownload(it, s["user_agent"], limit)
            else:
                lim = None
                if it.speed_limit_kb:
                    lim = RateLimiter(it.speed_limit_kb * 1024)
                    self.item_limiters[iid] = lim
                eng = SegmentedDownload(it, it.connections or s["connections"], s["retries"],
                                        s["user_agent"], [self.global_limiter, lim])
            t = threading.Thread(target=self._run_job, args=(iid, eng), daemon=True)
            self.jobs[iid] = (eng, t)
            self._speed_samples[iid] = []
            self._dirty = True
        t.start()

    def _run_job(self, iid, eng):
        it = self.items[iid]
        result = eng.run()
        with self.lock:
            if isinstance(eng, SegmentedDownload):
                it.segments = eng.snapshot()
            it.downloaded = eng.downloaded()
            it.speed = 0
            it.conns = 0
            it.status_text = ""
            if result == "completed":
                it.status = DONE
                it.finished = time.time()
                it.segments = []
                if it.size <= 0 and it.path and os.path.exists(it.path):
                    it.size = os.path.getsize(it.path)
                it.downloaded = max(it.size, it.downloaded)
            elif result == "paused":
                if it.status != QUEUED:
                    it.status = PAUSED
            else:
                it.status = ERROR
                it.error = eng.error or "Unknown error"
            self.jobs.pop(iid, None)
            self.item_limiters.pop(iid, None)
            self._dirty = True
        self.save(force=True)
        if result == "completed" and self.on_finished:
            try:
                self.on_finished(it)
            except Exception:  # noqa: BLE001
                pass
        self.pump()

    def pause(self, iid):
        with self.lock:
            job = self.jobs.get(iid)
            it = self.items.get(iid)
            if job:
                job[0].stop()
            elif it and it.status == QUEUED:
                it.status = PAUSED
            self._dirty = True

    def enqueue(self, iid):
        with self.lock:
            it = self.items.get(iid)
            if it and it.status in (PAUSED, ERROR):
                it.status = QUEUED
                it.error = ""
        self.pump()

    def remove(self, iid, delete_file=False):
        with self.lock:
            job = self.jobs.get(iid)
        if job:
            job[0].stop()
            job[1].join(timeout=5)
        with self.lock:
            it = self.items.pop(iid, None)
            if iid in self.order:
                self.order.remove(iid)
            self._dirty = True
        if it:
            part = (it.path + ".rdmpart") if it.path else ""
            if part and os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass
            if delete_file and it.path and os.path.exists(it.path):
                try:
                    os.remove(it.path)
                except OSError:
                    pass
        self.save(force=True)

    def redownload(self, iid):
        """Start a finished / failed item again from zero."""
        with self.lock:
            it = self.items.get(iid)
            if not it or iid in self.jobs:
                return
            it.segments = []
            it.downloaded = 0
            it.probed = False
            it.status = PAUSED
            if it.kind == "file":
                it.path = unique_path(os.path.join(it.folder, it.filename))
                it.filename = os.path.basename(it.path)
        self.start(iid)

    def pause_all(self):
        self.queue_running = False
        for iid in list(self.jobs):
            self.pause(iid)
        with self.lock:
            for it in self.items.values():
                if it.status == QUEUED:
                    it.status = PAUSED

    def resume_all(self):
        with self.lock:
            ids = [i for i in self.order if self.items[i].status in (PAUSED, ERROR)]
        for i in ids:
            self.enqueue(i)
        self.start_queue()

    # ---------- queue ----------
    def start_queue(self):
        self.queue_running = True
        self.pump()

    def stop_queue(self):
        self.queue_running = False
        with self.lock:
            ids = [i for i in self.jobs if self.items[i].status == ACTIVE]
        for i in ids:
            self.pause(i)
            with self.lock:
                self.items[i].status = QUEUED

    def pump(self):
        """Start queued items while there is a free slot."""
        empty = False
        with self.lock:
            limit = max(1, int(self.settings["max_parallel"]))
            running = len(self.jobs)
            waiting = [i for i in self.order if self.items[i].status == QUEUED]
            if self.queue_running and waiting:
                for iid in waiting[: max(0, limit - running)]:
                    self.items[iid].status = PAUSED
                    self.start(iid)
            elif self.queue_running and not waiting and running == 0:
                empty = True
        if empty:
            self.queue_running = False
            if self.on_queue_empty:
                try:
                    self.on_queue_empty()
                except Exception:  # noqa: BLE001
                    pass

    def set_speed_limit(self, kb):
        self.settings["speed_limit_kb"] = int(kb or 0)
        self.global_limiter.set_rate(int(kb or 0) * 1024)

    # ---------- live numbers ----------
    def tick(self):
        """Call ~2x per second from the UI: updates downloaded bytes and speed."""
        now = time.monotonic()
        with self.lock:
            for iid, (eng, _) in list(self.jobs.items()):
                it = self.items[iid]
                it.downloaded = eng.downloaded()
                it.conns = eng.active_connections()
                if it.downloaded > 0 and it.status_text == "Connecting...":
                    it.status_text = ""
                samples = self._speed_samples.setdefault(iid, [])
                samples.append((now, it.downloaded))
                while samples and now - samples[0][0] > 4:
                    samples.pop(0)
                if len(samples) >= 2 and samples[-1][0] > samples[0][0]:
                    it.speed = max(0.0, (samples[-1][1] - samples[0][1]) / (samples[-1][0] - samples[0][0]))
        self.save()

    def total_speed(self):
        with self.lock:
            return sum(self.items[i].speed for i in self.jobs if i in self.items)

    def shutdown(self):
        for iid in list(self.jobs):
            self.pause(iid)
        for iid, (_, t) in list(self.jobs.items()):
            t.join(timeout=3)
        self.save(force=True)
