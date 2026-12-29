"""Work out how a VR video is projected from the tags in its filename."""

import re
from pathlib import Path

EQUIRECTANGULAR = 0

# Checked in order. Values are the lens angle in degrees.
_TAGS = [
    (r"mkx200", 200),
    (r"vrca220", 220),
    (r"fisheye(\d{3})", None),
    (r"fisheye", 180),
    (r"(?<!\d)180(?!\d)", EQUIRECTANGULAR),
]


def detect_lens(path):
    """Return the fisheye angle, EQUIRECTANGULAR for VR180, or None if unknown."""
    name = Path(path).stem.lower()
    for pattern, angle in _TAGS:
        match = re.search(pattern, name)
        if match:
            return int(match.group(1)) if angle is None else angle
    return None
