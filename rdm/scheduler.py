"""Starts / stops the queue at set times and runs an action when it is done."""
import datetime
import subprocess
import sys

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _hm(text):
    try:
        h, m = text.strip().split(":")
        return int(h), int(m)
    except (ValueError, AttributeError):
        return None


class Scheduler:
    def __init__(self, settings, manager):
        self.settings = settings
        self.manager = manager
        self._last_fired = {}

    @property
    def cfg(self):
        return self.settings["scheduler"]

    def tick(self, now=None):
        """Call every ~15 s. Returns 'start', 'stop' or None."""
        c = self.cfg
        if not c.get("enabled"):
            return None
        now = now or datetime.datetime.now()
        if now.weekday() not in c.get("days", []):
            return None
        today = now.date().isoformat()
        for key, action in (("start_time", "start"), ("stop_time", "stop")):
            hm = _hm(c.get(key, ""))
            if not hm:
                continue
            target = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
            # Fire once per day, within 2 minutes after the set time.
            if 0 <= (now - target).total_seconds() < 120 and self._last_fired.get(key) != today:
                self._last_fired[key] = today
                if action == "start":
                    self.manager.start_queue()
                else:
                    self.manager.stop_queue()
                return action
        return None


def run_after_action(action):
    """Windows power actions. Returns the command used (for showing / cancelling)."""
    if sys.platform != "win32":
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if action == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "60", "/c", "Downloads finished. Rongon's Download Manager will shut down the PC in 60 seconds."], creationflags=flags)
        return "shutdown"
    if action == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=flags)
        return "sleep"
    return None


def cancel_shutdown():
    if sys.platform == "win32":
        subprocess.Popen(["shutdown", "/a"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
