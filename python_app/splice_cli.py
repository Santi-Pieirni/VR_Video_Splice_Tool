"""Command-line access to the splice engine."""

import argparse
import sys
from fractions import Fraction

from media_index import MediaIndex
from splice_engine import SpliceEngine, SpliceError, plan_export


def parse_time(text):
    """Parse SS, MM:SS or HH:MM:SS, each with optional decimals."""
    seconds = Fraction(0)
    for part in text.split(":"):
        seconds = seconds * 60 + Fraction(part)
    return seconds


def parse_clip(text):
    start, separator, end = text.partition("-")
    if not separator:
        raise argparse.ArgumentTypeError("Clips look like 00:01:00.5-00:01:10")
    try:
        return parse_time(start), parse_time(end)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid clip: {text}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--clip", type=parse_clip, action="append", required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    shown = -1

    def show_progress(fraction, message):
        nonlocal shown
        percent = int(fraction * 100)
        if percent >= shown + 5 or percent == 100 != shown:
            shown = percent
            print(f"{percent:3d}%  {message}", flush=True)

    try:
        index = MediaIndex(args.input)
        clips = [clip for clip, _ in plan_export(index, args.clip)]
        for number, clip in enumerate(clips, 1):
            print(
                f"Clip {number}: {float(index.to_seconds(clip.start_pts)):.3f}-"
                f"{float(index.to_seconds(clip.end_pts)):.3f}"
            )
        SpliceEngine(index).export(clips, args.output, show_progress, args.overwrite)
    except (SpliceError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
