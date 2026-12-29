"""Read-only access to the frame structure of a video file."""

import os
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction

import av

NAL_BLA_N_LP = 18
NAL_CRA = 21
NAL_VPS = 32  # Lower types are pictures; this and above are headers and metadata.


def nal_type(nal):
    return (nal[0] >> 1) & 0x3F


def nal_length_size(extradata):
    """Return the size of each NAL unit's length prefix from an hvcC record."""
    if len(extradata) < 23 or extradata[0] != 1:
        raise ValueError("Video does not have an hvcC header")
    return (extradata[21] & 3) + 1


def split_nals(data, length_size):
    """Split a length-prefixed access unit into NAL units."""
    nals = []
    pos = 0
    while pos < len(data):
        size = int.from_bytes(data[pos : pos + length_size], "big")
        pos += length_size
        if size < 2 or pos + size > len(data):
            raise ValueError("Malformed HEVC packet")
        nals.append(data[pos : pos + size])
        pos += size
    return nals


def join_nals(nals, length_size):
    return b"".join(len(nal).to_bytes(length_size, "big") + nal for nal in nals)


def parse_x265_options(data):
    """Return the settings x265 embeds in its info SEI, or None if absent."""
    start = data.find(b"x265 (build")
    marker = data.find(b"options: ", start) if start >= 0 else -1
    if marker < 0:
        return None
    text = data[marker + 9 :].split(b"\x80")[0].decode("latin1")
    options = {}
    for token in text.split():
        key, has_value, value = token.partition("=")
        if has_value:
            options[key] = value
        elif key.startswith("no-"):
            options[key[3:]] = "0"
        else:
            options[key] = "1"
    return options


@dataclass(frozen=True)
class PacketInfo:
    pts: int
    dts: int
    is_keyframe: bool


class MediaIndex:
    """Keyframe table and on-demand frame structure for one video file."""

    def __init__(self, path):
        self.path = str(path)
        self.size = os.path.getsize(self.path)
        self._gops = {}
        with av.open(self.path) as container:
            if not container.streams.video:
                raise ValueError("File has no video stream")
            stream = container.streams.video[0]
            context = stream.codec_context
            self.codec = context.name
            extradata = bytes(context.extradata or b"")
            self.time_base = stream.time_base
            self.has_audio = bool(container.streams.audio)
            self.frame_ticks = max(1, round(1 / (stream.average_rate * self.time_base)))
            start = stream.start_time or 0
            if stream.duration:
                self.end_pts = start + stream.duration
            else:
                self.end_pts = round(
                    Fraction(container.duration, av.time_base) / self.time_base
                )
            if "mp4" in container.format.name:
                self.keyframe_dts = [
                    entry.timestamp
                    for entry in stream.index_entries
                    if entry.is_keyframe
                ]
            else:
                self.keyframe_dts = [
                    packet.dts
                    for packet in container.demux(stream)
                    if packet.is_keyframe and packet.dts is not None
                ]
        if not self.keyframe_dts:
            raise ValueError("Could not find any keyframes")

        self.length_size, self.x265_options = 4, None
        if self.codec == "hevc":
            self.length_size = nal_length_size(extradata)
            self.x265_options = parse_x265_options(extradata) or parse_x265_options(
                self._first_packet()
            )

    def _first_packet(self):
        with av.open(self.path) as container:
            return bytes(next(container.demux(video=0)))

    def to_seconds(self, ticks):
        return ticks * self.time_base

    def to_ticks(self, seconds):
        return round(Fraction(seconds) / self.time_base)

    def gop(self, index):
        """Return packets of one GOP in decode order."""
        if index not in self._gops:
            first = self.keyframe_dts[index]
            is_last = index + 1 == len(self.keyframe_dts)
            stop = None if is_last else self.keyframe_dts[index + 1]
            with av.open(self.path) as container:
                self._gops[index] = [
                    PacketInfo(p.pts, p.dts, p.is_keyframe)
                    for p in iter_packets(
                        container, container.streams.video[0], first, stop
                    )
                ]
        return self._gops[index]

    @property
    def reorder_depth(self):
        """Return how many frames decoding runs ahead of display."""
        first = self.gop(0)[0]
        depth = max(0, -(-(first.pts - first.dts) // self.frame_ticks))
        for packets in self._gops.values():
            shown = sorted(packet.pts for packet in packets)
            rank = {pts: i for i, pts in enumerate(shown)}
            depth = max(depth, *(i - rank[p.pts] for i, p in enumerate(packets)))
        return depth

    def keyframe_pts(self, index):
        return self.gop(index)[0].pts

    def keyframe_times(self):
        """Return every keyframe's time in seconds, accurate to a few frames.

        Exact display times would need a read per keyframe, so this assumes they all
        have the first keyframe's delay between decoding and display.
        """
        delay = self.keyframe_pts(0) - self.keyframe_dts[0]
        return [float(self.to_seconds(dts + delay)) for dts in self.keyframe_dts]

    @property
    def reference_span(self):
        """Return how many recent frames may still be in the decoder's buffer."""
        options = self.x265_options or {}
        return (int(options.get("ref", 4)) + 1) * (int(options.get("bframes", 4)) + 1)

    def keyframe_poc(self, index):
        """Return a keyframe's picture number, or None if it cannot collide."""
        if not self.x265_options:
            return None
        with av.open(self.path) as container:
            stream = container.streams.video[0]
            data = bytes(
                next(iter_packets(container, stream, self.keyframe_dts[index]))
            )
        picture = next(
            n for n in split_nals(data, self.length_size) if nal_type(n) < NAL_VPS
        )
        if nal_type(picture) != NAL_CRA:
            return None
        # x265 keyframe slices start 1 x 1 011, followed by the picture number.
        size = int(self.x265_options.get("log2-max-poc-lsb", 8))
        bits = f"{int.from_bytes(picture[2:6], 'big'):032b}"
        if bits[0] != "1" or bits[2:6] != "1011":
            raise ValueError("Unexpected keyframe header in an x265 file")
        return int(bits[6 : 6 + size], 2)

    def keyframe_at_or_before(self, pts):
        """Return the index of the last keyframe displayed at or before pts."""
        index = max(0, bisect_right(self.keyframe_dts, pts) - 1)
        while index > 0 and self.keyframe_pts(index) > pts:
            index -= 1
        return index


def iter_packets(container, stream, first_dts, stop_dts=None):
    """Yield packets with first_dts <= dts < stop_dts in decode order."""
    container.seek(first_dts, stream=stream, backward=True)
    for packet in container.demux(stream):
        if packet.dts is None or packet.dts < first_dts:
            continue
        if stop_dts is not None and packet.dts >= stop_dts:
            return
        yield packet
