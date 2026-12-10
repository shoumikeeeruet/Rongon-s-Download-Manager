"""Small helpers: sizes, file names, categories."""
import os
import re
import sys
import time
from urllib.parse import urlparse, unquote

CATEGORIES = {
    "Video": {"mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "3gp", "mpeg", "mpg", "ts"},
    "Music": {"mp3", "m4a", "aac", "flac", "wav", "ogg", "opus", "wma"},
    "Documents": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "epub", "csv", "odt"},
    "Compressed": {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "img"},
    "Programs": {"exe", "msi", "apk", "msix", "appx", "dmg", "deb", "rpm", "bat"},
    "Images": {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "tiff", "heic"},
}

# Extensions the browser extension / clipboard watcher will catch.
CATCH_EXTS = set().union(*CATEGORIES.values()) - {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "txt", "csv"}


def resource_path(*parts):
    """Path to bundled files (works for source run and PyInstaller exe)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


def human_size(n):
    if n is None or n < 0:
        return "Unknown"
    units = ["B", "KB", "MB", "GB", "TB"]
    f = float(n)
    for u in units:
        if f < 1024 or u == units[-1]:
            return f"{f:.0f} {u}" if u == "B" else f"{f:.2f} {u}"
        f /= 1024
    return f"{n} B"


def human_speed(bps):
    if not bps or bps <= 0:
        return ""
    return human_size(bps) + "/s"


def human_eta(seconds):
    if seconds is None or seconds < 0 or seconds == float("inf"):
        return ""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s"
    return f"{s}s"


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_filename(name, default="download"):
    name = unquote(name or "").strip().strip(".")
    name = _BAD.sub("_", name)
    name = re.sub(r"\s+", " ", name)
    if not name:
        name = default
    if len(name) > 180:
        root, ext = os.path.splitext(name)
        name = root[: 180 - len(ext)] + ext
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
    if os.path.splitext(name)[0].upper() in reserved:
        name = "_" + name
    return name


def filename_from_url(url):
    path = urlparse(url).path
    base = os.path.basename(path.rstrip("/"))
    return safe_filename(base) if base else "download"


def filename_from_disposition(cd):
    if not cd:
        return None
    m = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)", cd)
    if m:
        return safe_filename(m.group(1).strip('"'))
    m = re.search(r'filename\s*=\s*"([^"]+)"', cd) or re.search(r"filename\s*=\s*([^;]+)", cd)
    if m:
        raw = m.group(1).strip().strip('"')
        try:  # servers often send UTF-8 bytes as latin-1
            raw = raw.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        return safe_filename(raw)
    return None


def ext_of(name):
    return os.path.splitext(name or "")[1].lower().lstrip(".")


def category_for(name):
    e = ext_of(name)
    for cat, exts in CATEGORIES.items():
        if e in exts:
            return cat
    return "General"


def unique_path(path):
    if not os.path.exists(path) and not os.path.exists(path + ".rdmpart"):
        return path
    root, ext = os.path.splitext(path)
    i = 1
    while True:
        p = f"{root} ({i}){ext}"
        if not os.path.exists(p) and not os.path.exists(p + ".rdmpart"):
            return p
        i += 1


def looks_like_url(text):
    text = (text or "").strip()
    return bool(re.match(r"^(https?|ftp)://\S+$", text, re.I))


def now():
    return time.time()
