"""Multi-part (segmented) HTTP downloader.

How it works
------------
* The file is split into parts. Each part is fetched by its own connection
  with an HTTP Range request and written straight into its place in one
  ``.rdmpart`` file.
* When a connection finishes its part early, it takes half of the biggest
  part that is still running ("dynamic splitting"). So all connections stay
  busy until the very end - this is what makes IDM-style downloads fast.
* Progress of every part is kept in ``item.segments`` so a download can be
  paused, the app closed, and the download resumed later.
"""
import os
import re
import threading
import time

import requests

from ..util import filename_from_disposition, filename_from_url

CHUNK = 64 * 1024
MIN_PART = 512 * 1024          # never start with parts smaller than this
MIN_SPLIT = 256 * 1024         # only split a running part if > 2 * this is left
FATAL_CODES = {400, 401, 403, 404, 405, 410, 451}


class DownloadError(Exception):
    pass


class _NotResumable(Exception):
    pass


def make_session(user_agent=None, headers=None):
    s = requests.Session()
    s.headers["User-Agent"] = user_agent or "Mozilla/5.0"
    s.headers["Accept-Encoding"] = "identity"   # keep byte ranges exact
    for k, v in (headers or {}).items():
        if v:
            s.headers[k] = v
    adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=64, max_retries=0)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    return s


def probe(url, user_agent=None, headers=None, timeout=20):
    """Ask the server about a file. Returns a dict with
    size (-1 if unknown), resumable, filename, content_type, final_url."""
    s = make_session(user_agent, headers)
    try:
        r = s.get(url, headers={"Range": "bytes=0-"}, stream=True, timeout=timeout, allow_redirects=True)
        try:
            if r.status_code in FATAL_CODES or r.status_code >= 500:
                raise DownloadError(f"Server answered HTTP {r.status_code}")
            size = -1
            resumable = False
            if r.status_code == 206:
                m = re.search(r"/(\d+)\s*$", r.headers.get("Content-Range", ""))
                if m:
                    size = int(m.group(1))
                    resumable = True
            if size < 0:
                cl = r.headers.get("Content-Length")
                if cl and cl.isdigit():
                    size = int(cl)
            name = filename_from_disposition(r.headers.get("Content-Disposition")) or filename_from_url(r.url)
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            return {
                "size": size,
                "resumable": resumable and size > 0,
                "filename": name,
                "content_type": ctype,
                "final_url": r.url,
            }
        finally:
            r.close()
    finally:
        s.close()


class SegmentedDownload:
    """Runs one file download. Call run() in a thread; call stop() to pause."""

    def __init__(self, item, connections=16, retries=10, user_agent=None, limiters=()):
        self.item = item
        self.connections = max(1, int(connections))
        self.retries = max(0, int(retries))
        self.user_agent = user_agent
        self.limiters = [l for l in limiters if l is not None]
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.active = set()          # indexes of parts being downloaded
        self.error = None
        self.part_path = None

    # ---------- public ----------
    def stop(self):
        self.stop_event.set()

    def downloaded(self):
        with self.lock:
            return sum(max(0, s[2] - s[0]) for s in self.item.segments)

    def snapshot(self):
        with self.lock:
            return [list(s) for s in self.item.segments]

    def active_connections(self):
        with self.lock:
            return len(self.active)

    def run(self):
        """Blocking. Returns 'completed', 'paused' or 'error'."""
        it = self.item
        try:
            self._prepare()
        except Exception as e:  # noqa: BLE001
            self.error = _nice_error(e)
            return "error"
        if self.stop_event.is_set():
            return "paused"

        for _ in range(3):
            workers = 1 if not it.resumable else self.connections
            threads = [threading.Thread(target=self._worker, daemon=True) for _ in range(workers)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            if self.error == "__restart__":
                # Server ignored Range: start again with one connection.
                self.error = None
                self.stop_event.clear()
                with open(self.part_path, "wb"):
                    pass
                continue
            break

        if self._all_done():
            try:
                self._finish()
            except Exception as e:  # noqa: BLE001
                self.error = _nice_error(e)
                return "error"
            return "completed"
        if self.stop_event.is_set() and not self.error:
            return "paused"
        return "error"

    # ---------- setup ----------
    def _prepare(self):
        it = self.item
        if it.segments:
            # Resuming: check the file on the server did not change.
            try:
                info = probe(it.url, self.user_agent, it.headers)
                if it.size > 0 and info["size"] > 0 and info["size"] != it.size:
                    it.segments = []          # changed -> start again
                    it.size = info["size"]
                    it.resumable = info["resumable"]
                elif not info["resumable"]:
                    it.resumable = False
            except DownloadError:
                raise
            except Exception:  # noqa: BLE001
                pass  # network hiccup; workers will retry
        if not it.segments:
            if not it.probed:
                info = probe(it.url, self.user_agent, it.headers)
                it.size = info["size"]
                it.resumable = info["resumable"]
                it.probed = True
            it.segments = self._initial_segments()

        if not it.resumable:
            # Server can't continue a broken download -> always start from 0.
            it.segments = [[0, it.size - 1 if it.size > 0 else -1, 0]]

        os.makedirs(os.path.dirname(it.path) or ".", exist_ok=True)
        self.part_path = it.path + ".rdmpart"
        if not os.path.exists(self.part_path):
            with open(self.part_path, "wb") as f:
                if it.size > 0 and it.resumable:
                    _make_sparse(f)
                    f.truncate(it.size)
        elif not it.resumable:
            with open(self.part_path, "wb"):
                pass

    def _initial_segments(self):
        it = self.item
        if not it.resumable or it.size <= 0:
            return [[0, it.size - 1 if it.size > 0 else -1, 0]]
        n = max(1, min(self.connections, it.size // MIN_PART))
        step = it.size // n
        segs = []
        for i in range(n):
            start = i * step
            end = it.size - 1 if i == n - 1 else (i + 1) * step - 1
            segs.append([start, end, start])
        return segs

    # ---------- part scheduling ----------
    def _seg_done(self, s):
        return s[1] >= 0 and s[2] > s[1]

    def _all_done(self):
        with self.lock:
            segs = self.item.segments
            if not segs:
                return False
            return all(self._seg_done(s) for s in segs)

    def _next_segment(self):
        with self.lock:
            segs = self.item.segments
            for i, s in enumerate(segs):
                if i not in self.active and not self._seg_done(s):
                    self.active.add(i)
                    return i
            if not self.item.resumable:
                return None
            # Steal half of the biggest running part.
            best, best_left = None, 0
            for i in self.active:
                s = segs[i]
                if s[1] < 0:
                    continue
                left = s[1] - s[2] + 1
                if left > best_left:
                    best, best_left = i, left
            if best is None or best_left <= 2 * MIN_SPLIT:
                return None
            s = segs[best]
            mid = s[2] + best_left // 2
            segs.append([mid, s[1], mid])
            s[1] = mid - 1
            idx = len(segs) - 1
            self.active.add(idx)
            return idx

    # ---------- worker ----------
    def _worker(self):
        session = make_session(self.user_agent, self.item.headers)
        try:
            while not self.stop_event.is_set() and self.error is None:
                idx = self._next_segment()
                if idx is None:
                    return
                try:
                    self._download_segment(session, idx)
                finally:
                    with self.lock:
                        self.active.discard(idx)
        finally:
            session.close()

    def _download_segment(self, session, idx):
        it = self.item
        attempt = 0
        while not self.stop_event.is_set() and self.error is None:
            with self.lock:
                if not it.resumable and it.segments[idx][2] > 0:
                    it.segments[idx][2] = 0     # can't continue: start from 0
                start, end, pos = it.segments[idx]
            if end >= 0 and pos > end:
                return
            headers = {}
            if it.resumable:
                headers["Range"] = f"bytes={pos}-{end}" if end >= 0 else f"bytes={pos}-"
            progressed = False
            try:
                with session.get(it.url, headers=headers, stream=True, timeout=(20, 40)) as r:
                    if r.status_code in FATAL_CODES:
                        self.error = f"Server refused the download (HTTP {r.status_code}). The link may have expired."
                        return
                    if r.status_code >= 400:
                        raise DownloadError(f"HTTP {r.status_code}")
                    if it.resumable and r.status_code != 206:
                        raise _NotResumable()
                    with open(self.part_path, "r+b") as f:
                        f.seek(pos)
                        for chunk in r.iter_content(CHUNK):
                            if self.stop_event.is_set():
                                return
                            if not chunk:
                                continue
                            with self.lock:
                                cur_end = it.segments[idx][1]
                                cur_pos = it.segments[idx][2]
                            if cur_end >= 0:
                                left = cur_end - cur_pos + 1
                                if left <= 0:
                                    break
                                if len(chunk) > left:
                                    chunk = chunk[:left]
                            for lim in self.limiters:
                                lim.consume(len(chunk), self.stop_event)
                            f.write(chunk)
                            with self.lock:
                                it.segments[idx][2] = cur_pos + len(chunk)
                            progressed = True
                            if cur_end >= 0 and cur_pos + len(chunk) > cur_end:
                                break
                # Stream ended.
                with self.lock:
                    s = it.segments[idx]
                    if s[1] < 0:            # unknown size: finished when stream ends
                        s[1] = s[2] - 1
                        it.size = s[2]
                        return
                    if s[2] > s[1]:
                        return
                raise DownloadError("Connection closed early")
            except _NotResumable:
                with self.lock:
                    it.resumable = False
                self._reset_to_single()
                return
            except (requests.RequestException, DownloadError, OSError) as e:
                if self.stop_event.is_set():
                    return
                if progressed:
                    attempt = 0
                attempt += 1
                if attempt > self.retries:
                    self.error = _nice_error(e)
                    return
                self._sleep(min(2 ** attempt, 15))

    def _reset_to_single(self):
        with self.lock:
            size = self.item.size
            self.item.segments[:] = [[0, size - 1 if size > 0 else -1, 0]]
        self.error = "__restart__"
        self.stop_event.set()

    def _sleep(self, sec):
        end = time.monotonic() + sec
        while time.monotonic() < end and not self.stop_event.is_set():
            time.sleep(0.2)

    # ---------- finish ----------
    def _finish(self):
        it = self.item
        if it.size > 0 and os.path.getsize(self.part_path) != it.size:
            with open(self.part_path, "r+b") as f:
                f.truncate(it.size)
        target = it.path
        if os.path.exists(target):
            root, ext = os.path.splitext(target)
            i = 1
            while os.path.exists(f"{root} ({i}){ext}"):
                i += 1
            target = f"{root} ({i}){ext}"
            it.path = target
            it.filename = os.path.basename(target)
        os.replace(self.part_path, target)


def _make_sparse(f):
    """On Windows, mark the file sparse. Without this, NTFS fills the file with
    zeros before a part can write far into it, which makes big files slow."""
    if os.name != "nt":
        return
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        FSCTL_SET_SPARSE = 0x000900C4
        handle = msvcrt.get_osfhandle(f.fileno())
        returned = wintypes.DWORD()
        ctypes.windll.kernel32.DeviceIoControl(wintypes.HANDLE(handle), FSCTL_SET_SPARSE, None, 0, None, 0,
                                               ctypes.byref(returned), None)
    except Exception:  # noqa: BLE001
        pass


def _nice_error(e):
    if isinstance(e, requests.exceptions.ConnectionError):
        return "Could not connect to the server. Check your internet."
    if isinstance(e, requests.exceptions.Timeout):
        return "The server is not answering (timeout)."
    if isinstance(e, PermissionError):
        return "No permission to write the file. Choose another folder."
    if isinstance(e, OSError) and getattr(e, "errno", None) == 28:
        return "Disk is full."
    return str(e) or e.__class__.__name__
