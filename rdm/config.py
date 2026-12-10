"""Settings stored as JSON in the user's app-data folder."""
import json
import os
import threading


def data_dir():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "RongonsDM")
    os.makedirs(d, exist_ok=True)
    return d


def default_download_dir():
    return os.path.join(os.path.expanduser("~"), "Downloads")


DEFAULTS = {
    "download_dir": default_download_dir(),
    "use_category_folders": True,
    "connections": 16,           # parts per file
    "max_parallel": 3,           # files at the same time
    "speed_limit_kb": 0,         # 0 = no limit (all downloads together)
    "retries": 10,
    "clipboard_watch": True,
    "show_add_dialog": True,     # ask before starting a caught download
    "start_minimized": False,
    "minimize_to_tray": True,
    "notify_done": True,
    "dark_theme": True,
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "video_quality": "best",     # best / 2160 / 1440 / 1080 / 720 / 480 / 360 / audio
    "scheduler": {
        "enabled": False,
        "start_time": "02:00",
        "stop_time": "",
        "days": [0, 1, 2, 3, 4, 5, 6],
        "after_done": "none",    # none / exit / sleep / shutdown
    },
}


class Settings:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "settings.json")
        self._lock = threading.Lock()
        self.data = json.loads(json.dumps(DEFAULTS))
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for k, v in saved.items():
                if k == "scheduler" and isinstance(v, dict):
                    self.data["scheduler"].update(v)
                else:
                    self.data[k] = v
        except (OSError, ValueError):
            pass

    def __getitem__(self, k):
        return self.data.get(k, DEFAULTS.get(k))

    def __setitem__(self, k, v):
        self.data[k] = v

    def save(self):
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp, self.path)
