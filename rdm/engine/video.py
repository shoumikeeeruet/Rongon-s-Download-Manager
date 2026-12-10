"""Video / audio grabber built on yt-dlp (supports YouTube, Facebook and 1000+ sites)."""
import os
import shutil
import threading

from ..util import resource_path

QUALITIES = [
    ("best", "Best quality"),
    ("2160", "4K (2160p)"),
    ("1440", "1440p"),
    ("1080", "1080p (Full HD)"),
    ("720", "720p (HD)"),
    ("480", "480p"),
    ("360", "360p"),
    ("audio", "Audio only (MP3)"),
]


def ffmpeg_dir():
    """Folder with ffmpeg.exe (bundled in the app), or None."""
    for d in (resource_path("ffmpeg"), resource_path()):
        for name in ("ffmpeg.exe", "ffmpeg"):
            if os.path.isfile(os.path.join(d, name)):
                return d
    found = shutil.which("ffmpeg")
    return os.path.dirname(found) if found else None


def deno_path():
    """Deno runs YouTube's JavaScript checks. Without it YouTube gives
    'Requested format is not available'."""
    for name in ("deno.exe", "deno"):
        p = resource_path("deno", name)
        if os.path.isfile(p):
            return p
    return shutil.which("deno")


def engine_opts():
    """Options every yt-dlp call needs (JavaScript runtime for YouTube)."""
    runtimes = {}
    d = deno_path()
    if d:
        runtimes["deno"] = {"path": d}
    node = shutil.which("node")
    if node:
        runtimes["node"] = {"path": node}
    opts = {"js_runtimes": runtimes or {"deno": {}}}
    import importlib.util

    if importlib.util.find_spec("yt_dlp_ejs") is None:   # solver scripts not bundled
        opts["remote_components"] = ["ejs:github"]
    return opts


def clean_headers(url, headers, user_agent=None):
    """yt-dlp picks its own browser identity per site; for YouTube, browser
    cookies/User-Agent from the extension often break it, so drop them there."""
    out = {k: v for k, v in (headers or {}).items() if v and k.lower() != "user-agent"}
    host = (url.split("/")[2] if "://" in url else "").lower()
    if any(h in host for h in ("youtube.com", "youtu.be", "googlevideo.com")):
        out.pop("Cookie", None)
    return out


def format_for(quality, have_ffmpeg=True):
    if quality == "audio":
        return "bestaudio/best"
    if not have_ffmpeg:
        # Without ffmpeg we can't join video + audio, so use single files.
        if quality == "best":
            return "b/bv*/ba"
        return f"b[height<={quality}]/b/bv*/ba"
    if quality == "best":
        return "bv*+ba/b/bv*/ba"
    return f"bv*[height<={quality}]+ba/b[height<={quality}]/bv*+ba/b/bv*/ba"


class _Quiet:
    """Keeps yt-dlp quiet but remembers warnings (shown when something fails)."""

    def __init__(self):
        self.warnings = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        self.warnings.append(str(msg))

    def error(self, msg):
        self.warnings.append(str(msg))


class _Cancelled(Exception):
    pass


def fetch_info(url, headers=None, timeout=30):
    """Returns dict: title, duration, thumbnail, heights(list), extractor, is_playlist."""
    import yt_dlp

    log = _Quiet()
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": timeout,
        "logger": log,
        "http_headers": clean_headers(url, headers),
        "ignore_no_formats_error": True,
    }
    opts.update(engine_opts())
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("_type") == "playlist" and info.get("entries"):
        first = next((e for e in info["entries"] if e), None)
        if first:
            info = first
    heights = sorted({f.get("height") for f in info.get("formats") or [] if f.get("height")}, reverse=True)
    size = info.get("filesize") or info.get("filesize_approx") or -1
    return {
        "title": info.get("title") or "video",
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "heights": heights,
        "extractor": info.get("extractor_key") or info.get("extractor") or "",
        "size": size,
        "webpage_url": info.get("webpage_url") or url,
        "warnings": log.warnings[-6:],
    }


def is_supported_site(url):
    """True if a yt-dlp extractor (other than the generic one) knows this URL."""
    try:
        import yt_dlp

        for ie in yt_dlp.extractor.gen_extractor_classes():
            if ie.ie_key() == "Generic":
                continue
            if ie.suitable(url):
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


class VideoDownload:
    def __init__(self, item, user_agent=None, speed_limit=0, fragments=8):
        self.item = item
        self.user_agent = user_agent
        self.speed_limit = speed_limit
        self.fragments = fragments
        self.stop_event = threading.Event()
        self.error = None
        self._files = {}
        self.lock = threading.Lock()
        self.stage = ""

    def stop(self):
        self.stop_event.set()

    def downloaded(self):
        with self.lock:
            return sum(d for d, _ in self._files.values())

    def active_connections(self):
        return self.fragments if self.stage == "downloading" else 0

    def _hook(self, d):
        if self.stop_event.is_set():
            raise _Cancelled()
        fn = d.get("filename") or "x"
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            with self.lock:
                self._files[fn] = (d.get("downloaded_bytes") or 0, total)
                tot = sum(t for _, t in self._files.values())
            self.stage = "downloading"
            title = (d.get("info_dict") or {}).get("title")
            if title and not self.item.path:
                ext = "mp3" if self.item.video_quality == "audio" else "mp4"
                self.item.filename = f"{title[:150]}.{ext}"
            if tot:
                self.item.size = int(tot)
        elif d.get("status") == "finished":
            with self.lock:
                done, total = self._files.get(fn, (0, 0))
                total = total or d.get("total_bytes") or done
                self._files[fn] = (total, total)

    def _pp_hook(self, d):
        if d.get("status") == "started":
            self.stage = "processing"
            self.item.status_text = "Joining video and audio..." if "Merger" in (d.get("postprocessor") or "") else "Processing..."

    def run(self):
        import yt_dlp

        it = self.item
        ff = ffmpeg_dir()
        quality = it.video_quality or "best"
        headers = clean_headers(it.url, it.headers)
        opts = {
            "format": format_for(quality, bool(ff)),
            "outtmpl": os.path.join(it.folder, "%(title).150B.%(ext)s"),
            "noplaylist": True,
            "continuedl": True,
            "concurrent_fragment_downloads": self.fragments,
            "retries": 10,
            "fragment_retries": 10,
            "progress_hooks": [self._hook],
            "postprocessor_hooks": [self._pp_hook],
            "quiet": True,
            "no_warnings": True,
            "logger": _Quiet(),
            "windowsfilenames": True,
            "http_headers": headers,
            "overwrites": False,
        }
        opts.update(engine_opts())
        if ff:
            opts["ffmpeg_location"] = ff
            if quality == "audio":
                opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]
            else:
                opts["merge_output_format"] = "mp4"
        if self.speed_limit:
            opts["ratelimit"] = int(self.speed_limit)
        os.makedirs(it.folder, exist_ok=True)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(it.url, download=True)
                if info.get("_type") == "playlist" and info.get("entries"):
                    info = next((e for e in info["entries"] if e), info)
                path = None
                rd = info.get("requested_downloads") or []
                if rd:
                    path = rd[-1].get("filepath") or rd[-1].get("_filename")
                if not path:
                    path = ydl.prepare_filename(info)
                if path:
                    it.path = path
                    it.filename = os.path.basename(path)
                    if os.path.exists(path):
                        it.size = os.path.getsize(path)
                        with self.lock:
                            self._files = {"final": (it.size, it.size)}
            return "completed"
        except _Cancelled:
            return "paused"
        except yt_dlp.utils.DownloadError as e:
            if self.stop_event.is_set():
                return "paused"
            msg = str(e).replace("ERROR: ", "")
            self.error = msg[:300]
            return "error"
        except Exception as e:  # noqa: BLE001
            if self.stop_event.is_set():
                return "paused"
            self.error = str(e)[:300] or e.__class__.__name__
            return "error"
