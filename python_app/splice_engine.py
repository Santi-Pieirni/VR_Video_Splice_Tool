"""Cut and join video clips by copying the source without re-encoding."""

import heapq
import os
import shutil
import threading
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
from media_index import (
    NAL_BLA_N_LP,
    NAL_CRA,
    iter_packets,
    join_nals,
    nal_type,
    split_nals,
)


class SpliceError(Exception):
    """An export could not be completed safely."""


class SpliceCancelled(SpliceError):
    """The export was cancelled by the user."""


@dataclass(frozen=True)
class ClipPlan:
    """One clip in source ticks.

    Frames displayed in [start_pts, end_pts) are kept. They are stored in the
    packets decoded in [start_dts, stop_dts).
    """

    start_pts: int
    end_pts: int
    start_dts: int
    stop_dts: int

    @property
    def duration(self):
        return self.end_pts - self.start_pts


def plan_export(index, ranges):
    """Plan (start, end) times in seconds as joinable clips.

    Returns [(clip, [range numbers])]. Ranges share a clip when they touch, or when
    the gap between them is too short to remove without repeating frames.
    """
    groups = []
    for number, (start, end) in enumerate(ranges):
        if start >= end:
            raise SpliceError(f"Segment {number + 1} must end after it starts")
        if groups and groups[-1][1] == start:
            groups[-1] = (groups[-1][0], end, [*groups[-1][2], number])
        else:
            groups.append((start, end, [number]))

    avoid_collisions = False
    while True:
        planned = []
        avoid = None
        for start, end, numbers in reversed(groups):
            clip = plan_clip(index, start, end, avoid)
            planned.insert(0, (clip, numbers))
            if avoid_collisions:
                avoid = index.keyframe_poc(index.keyframe_dts.index(clip.start_dts))
        for i in range(len(groups) - 1):
            (start, end, numbers), (next_start, next_end, more) = groups[i : i + 2]
            overlaps = planned[i + 1][0].start_pts < planned[i][0].end_pts
            if end <= next_start and overlaps:
                groups[i : i + 2] = [(start, next_end, numbers + more)]
                break
        else:
            if avoid_collisions:
                return planned
            avoid_collisions = True


def plan_clip(index, start, end, avoid_poc=None):
    """Plan one clip from the keyframe nearest its start; end is exclusive.

    Some decoders drop a spliced keyframe whose picture number matches a frame
    they still hold. avoid_poc is the number used by the keyframe after this clip.
    """
    wanted, end_ticks = index.to_ticks(start), index.to_ticks(end)
    if wanted >= end_ticks:
        raise SpliceError("Clip end must be after its start")
    if wanted >= index.end_pts:
        raise SpliceError("Clip starts after the end of the video")

    key = index.keyframe_at_or_before(max(wanted, 0))
    if key + 1 < len(index.keyframe_dts):
        next_pts = index.keyframe_pts(key + 1)
        if next_pts < end_ticks and next_pts - wanted < wanted - index.keyframe_pts(
            key
        ):
            key += 1
    return _plan_from_keyframe(index, key, end_ticks, avoid_poc)


def _plan_from_keyframe(index, key, end_ticks, avoid_poc):
    """End the clip after the complete B-frame group nearest end_ticks."""
    first = index.gop(key)[0]
    near_end = max(key, index.keyframe_at_or_before(end_ticks))
    last = min(near_end + 1, len(index.keyframe_dts) - 1)
    packets = [
        packet
        for gop in range(max(key, near_end - 1), last + 1)
        for packet in index.gop(gop)
        if packet.pts >= first.pts
    ]
    next_pts = [index.end_pts] * len(packets)
    for i in range(len(packets) - 2, -1, -1):
        next_pts[i] = min(next_pts[i + 1], packets[i + 1].pts)

    first_poc = (index.keyframe_poc(key) or 0) if avoid_poc is not None else 0
    best = None
    highest = first.pts
    for packet, boundary in zip(packets, next_pts):
        highest = max(highest, packet.pts)
        poc = first_poc + (highest - first.pts) // index.frame_ticks
        collides = (
            avoid_poc is not None and poc - index.reference_span <= avoid_poc <= poc
        )
        if highest < boundary and not collides:
            distance = abs(boundary - end_ticks)
            if best is None or distance < best[0]:
                best = (distance, boundary, packet.dts + 1)
    if best is None:
        raise SpliceError("Could not find a clean place to end the clip")
    return ClipPlan(first.pts, best[1], first.dts, best[2])


def mark_splice(data, length_size):
    """Relabel a CRA picture as BLA; only the NAL header bits change."""
    nals = [
        bytes([(nal[0] & 0x81) | (NAL_BLA_N_LP << 1)]) + nal[1:]
        if nal_type(nal) == NAL_CRA
        else nal
        for nal in split_nals(data, length_size)
    ]
    return join_nals(nals, length_size)


class SpliceEngine:
    """Exports planned clips to a single MP4."""

    def __init__(self, index):
        self.index = index
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def _check_cancelled(self):
        if self.cancel_event.is_set():
            raise SpliceCancelled("Export cancelled")

    def export(self, clips, output, on_progress=None, overwrite=False):
        """Write clips to output. on_progress receives (fraction, message)."""
        output = Path(output)
        if not clips:
            raise SpliceError("No clips to export")
        if output.resolve() == Path(self.index.path).resolve():
            raise SpliceError("Output cannot replace the source video")
        if output.exists() and not overwrite:
            raise SpliceError(f"Output already exists: {output}")

        report = on_progress or (lambda fraction, message: None)
        partial = output.with_name(output.name + ".partial")
        try:
            needed = self.estimate_size(clips) * 1.1
            free = shutil.disk_usage(output.parent).free
            if free < needed:
                raise SpliceError(
                    f"Not enough disk space: about {needed / 1e9:.1f} GB needed, "
                    f"{free / 1e9:.1f} GB free"
                )
            self._mux(clips, partial, report)
            self._check_cancelled()
            os.replace(partial, output)
        except (av.error.FFmpegError, OSError, ValueError) as exc:
            raise SpliceError(str(exc)) from exc
        finally:
            partial.unlink(missing_ok=True)
        report(1.0, "Export complete")

    def estimate_size(self, clips):
        """Estimate the output size in bytes from the source's average bitrate."""
        kept = sum(clip.duration for clip in clips)
        return self.index.size * kept / max(self.index.end_pts, 1)

    def _video_packets(self, clips):
        """Yield (time, stream kind, pts, dts, duration, is keyframe, data)."""
        index = self.index
        depth = index.reorder_depth
        waiting = []
        position = offset = 0
        with av.open(index.path) as container:
            stream = container.streams.video[0]
            for number, clip in enumerate(clips):
                for packet in iter_packets(
                    container, stream, clip.start_dts, clip.stop_dts
                ):
                    # Leading frames need the previous GOP, which is not in the clip.
                    if packet.pts < clip.start_pts:
                        continue
                    data = bytes(packet)
                    if (
                        number
                        and index.codec == "hevc"
                        and packet.pts == clip.start_pts
                    ):
                        data = mark_splice(data, index.length_size)
                    pts = offset + packet.pts - clip.start_pts
                    heapq.heappush(waiting, pts)
                    if position < depth:
                        dts = (position - depth) * index.frame_ticks
                    else:
                        dts = heapq.heappop(waiting)
                    if dts > pts:
                        raise SpliceError("Unexpected frame order in the source video")
                    position += 1
                    yield (
                        float(index.to_seconds(dts)), 0, pts, dts,
                        index.frame_ticks, packet.is_keyframe, data,
                    )  # fmt: skip
                offset += clip.duration

    def _audio_packets(self, clips):
        """Yield whole audio packets, keeping each clip within half a packet of sync."""
        index = self.index
        with av.open(index.path) as container:
            stream = container.streams.audio[0]
            base = stream.time_base
            position = None
            clip_end = Fraction(0)
            for clip in clips:
                shift = index.to_seconds(clip.start_pts) - clip_end
                clip_end += index.to_seconds(clip.duration)
                seek_time = shift + (position or 0) * base - Fraction(1, 2)
                container.seek(
                    max(0, round(seek_time / base)), stream=stream, backward=True
                )
                for packet in container.demux(stream):
                    if packet.pts is None or not packet.duration:
                        continue
                    half = Fraction(packet.duration, 2)
                    if position is None:
                        is_aac = stream.codec_context.name == "aac"
                        position = -packet.duration if is_aac else 0
                    if packet.pts + half <= position + shift / base:
                        continue
                    if position + half > clip_end / base:
                        break
                    yield (
                        float(position * base), 1, position, position,
                        packet.duration, True, bytes(packet),
                    )  # fmt: skip
                    position += packet.duration

    def _mux(self, clips, path, report):
        index = self.index
        total = sum(clip.duration for clip in clips) / index.frame_ticks
        with (
            av.open(index.path) as source,
            av.open(str(path), "w", format="mp4") as target,
        ):
            target.metadata.update(source.metadata)
            inputs = [source.streams.video[0]]
            sources = [self._video_packets(clips)]
            if index.has_audio:
                inputs.append(source.streams.audio[0])
                sources.append(self._audio_packets(clips))
            outputs = [target.add_stream_from_template(stream) for stream in inputs]
            for stream, original in zip(outputs, inputs):
                stream.time_base = original.time_base
                stream.metadata.update(original.metadata)
            if index.codec == "hevc":
                outputs[0].codec_context.codec_tag = "hvc1"

            copied = 0
            for _, kind, pts, dts, duration, is_keyframe, data in heapq.merge(
                *sources, key=lambda item: item[0]
            ):
                packet = av.Packet(data)
                packet.stream = outputs[kind]
                packet.time_base = inputs[kind].time_base
                packet.pts, packet.dts, packet.duration = pts, dts, duration
                packet.is_keyframe = is_keyframe
                target.mux(packet)
                if kind == 0:
                    copied += 1
                    if copied % 60 == 0:
                        self._check_cancelled()
                        report(min(copied / total, 0.999), "Writing video")
