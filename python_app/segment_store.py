"""Keeps a video's segments in a small JSON file next to it."""

import json
import math
import os
from pathlib import Path

VERSION = 1


def store_path(video):
    return Path(f"{video}.splice.json")


def load_segments(video):
    """Return saved (start, end) pairs, or an empty list if nothing was saved."""
    try:
        text = store_path(video).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    try:
        data = json.loads(text)
        if data["version"] != VERSION:
            raise ValueError("unknown version")
        segments = [(float(s["start"]), float(s["end"])) for s in data["segments"]]
        if not all(0 <= start < end < math.inf for start, end in segments):
            raise ValueError("invalid times")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Could not read {store_path(video).name}: {exc}") from exc
    return segments


def save_segments(video, segments):
    """Save (start, end) pairs, or remove the file when there are none."""
    path = store_path(video)
    if not segments:
        path.unlink(missing_ok=True)
        return
    data = {
        "version": VERSION,
        "video": Path(video).name,
        "segments": [{"start": start, "end": end} for start, end in segments],
    }
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def set_aside(video):
    """Rename an unreadable file so that saving does not overwrite it."""
    path = store_path(video)
    os.replace(path, path.with_name(path.name + ".bad"))
