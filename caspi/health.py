"""Host-side health probe. Does not contact Discord or Canvas."""

import os
import time
from pathlib import Path


def heartbeat(folder, now, ok):
    tmp = folder / "heartbeat.tmp"
    tmp.write_text(str(now if ok else 0))
    tmp.replace(folder / "heartbeat")


def healthy(folder, now):
    try:
        stamp = int((folder / "heartbeat").read_text())
        return stamp > 0 and 0 <= now - stamp < 600
    except (ValueError, OSError):
        return False


if __name__ == "__main__":
    raise SystemExit(0 if healthy(Path(os.getenv("DATA_DIR", "data")), int(time.time())) else 1)
