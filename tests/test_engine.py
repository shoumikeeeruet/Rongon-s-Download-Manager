"""Engine tests with a local HTTP server. Run: python -m pytest tests -q"""
import hashlib
import os
import random
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rdm.config import Settings  # noqa: E402
from rdm.engine.segmented import SegmentedDownload, probe  # noqa: E402
from rdm.manager import DONE, PAUSED, Item, Manager  # noqa: E402

random.seed(1)
DATA = bytes(random.getrandbits(8) for _ in range(9 * 1024 * 1024 + 123))
SHA = hashlib.sha256(DATA).hexdigest()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    slow = 0.0          # seconds per 64 KB

    def log_message(self, *a):
        pass

    def do_GET(self):
        ranges = "/norange" not in self.path
        rng = self.headers.get("Range")
        start, end = 0, len(DATA) - 1
        if ranges and rng:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            start = int(m.group(1))
            if m.group(2):
                end = min(int(m.group(2)), len(DATA) - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(DATA)}")
        else:
            self.send_response(200)
        if ranges:
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Content-Disposition", 'attachment; filename="test file.bin"')
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        pos = start
        try:
            while pos <= end:
                n = min(65536, end - pos + 1)
                self.wfile.write(DATA[pos:pos + n])
                pos += n
                if H.slow:
                    time.sleep(H.slow)
        except (BrokenPipeError, ConnectionResetError):
            pass


def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def test_probe():
    srv, base = server()
    info = probe(base + "/file.bin")
    assert info["size"] == len(DATA) and info["resumable"] and info["filename"] == "test file.bin"
    info = probe(base + "/norange/file.bin")
    assert info["size"] == len(DATA) and not info["resumable"]
    srv.shutdown()


def test_multipart_download():
    H.slow = 0
    srv, base = server()
    d = tempfile.mkdtemp()
    it = Item(url=base + "/f.bin", path=os.path.join(d, "f.bin"))
    eng = SegmentedDownload(it, connections=8)
    assert eng.run() == "completed"
    assert sha(it.path) == SHA
    srv.shutdown()


def test_no_range_server():
    H.slow = 0
    srv, base = server()
    d = tempfile.mkdtemp()
    it = Item(url=base + "/norange/f.bin", path=os.path.join(d, "f.bin"))
    assert SegmentedDownload(it, connections=8).run() == "completed"
    assert sha(it.path) == SHA
    srv.shutdown()


def test_pause_resume_and_split():
    H.slow = 0.05
    srv, base = server()
    d = tempfile.mkdtemp()
    it = Item(url=base + "/f.bin", path=os.path.join(d, "f.bin"))
    eng = SegmentedDownload(it, connections=4)
    t = threading.Thread(target=lambda: setattr(eng, "res", eng.run()))
    t.start()
    time.sleep(0.7)
    eng.stop()
    t.join()
    assert eng.res == "paused"
    got = eng.downloaded()
    assert 0 < got < len(DATA)
    H.slow = 0
    eng2 = SegmentedDownload(it, connections=8)   # more connections -> parts get split
    assert eng2.run() == "completed"
    assert sha(it.path) == SHA
    assert len(it.segments) > 4                    # dynamic splitting happened
    srv.shutdown()


def test_manager_queue():
    H.slow = 0
    srv, base = server()
    d = tempfile.mkdtemp()
    s = Settings(os.path.join(d, "s.json"))
    s["download_dir"] = d
    s["max_parallel"] = 2
    m = Manager(s, os.path.join(d, "db.json"))
    empty = threading.Event()
    m.on_queue_empty = empty.set
    items = [m.add(base + f"/{i}.bin", filename=f"{i}.bin", start=False, queue=True) for i in range(4)]
    m.start_queue()
    assert empty.wait(30)
    for it in items:
        assert it.status == DONE, (it.status, it.error)
        assert sha(it.path) == SHA
    # Saved list loads back.
    m2 = Manager(s, os.path.join(d, "db.json"))
    assert len(m2.items) == 4
    srv.shutdown()


def test_speed_limit():
    H.slow = 0
    srv, base = server()
    d = tempfile.mkdtemp()
    s = Settings(os.path.join(d, "s.json"))
    s["download_dir"] = d
    s["use_category_folders"] = False
    m = Manager(s, os.path.join(d, "db.json"))
    m.set_speed_limit(2048)  # 2 MB/s
    t0 = time.time()
    it = m.add(base + "/a.bin", filename="a.bin")
    while it.status != DONE and time.time() - t0 < 20:
        time.sleep(0.1)
    took = time.time() - t0
    assert it.status == DONE
    assert took > 3.0, took        # 9 MB at 2 MB/s ~ 4.5 s
    assert it.status != PAUSED
    srv.shutdown()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            t = time.time()
            fn()
            print(f"OK  {name}  ({time.time() - t:.1f}s)")
