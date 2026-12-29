import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_app"))

from media_index import MediaIndex
from splice_engine import SpliceCancelled, SpliceEngine, SpliceError, plan_export

FPS = 60
# Only needed to generate the test video; the app itself does not use FFmpeg.
FFMPEG = shutil.which("ffmpeg") or "C:/ffmpeg/bin/ffmpeg.exe"


def decode(path):
    with av.open(str(path)) as container:
        return [
            (frame.pts * frame.time_base, frame.to_ndarray(format="yuv420p10le"))
            for frame in container.decode(video=0)
        ]


class SpliceEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.temp.name)
        cls.source = cls.folder / "source.mp4"
        subprocess.run(
            [
                FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i",
                f"testsrc2=size=320x192:rate={FPS}:duration=7", "-f", "lavfi", "-i",
                "sine=frequency=440:sample_rate=48000:duration=7", "-c:v", "libx265",
                "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1", "-x265-params",
                "open-gop=1:keyint=50:min-keyint=25:scenecut=0:bframes=4:log-level=error",
                "-c:a", "aac", "-shortest", str(cls.source),
            ],
            check=True,
        )  # fmt: skip
        cls.index = MediaIndex(cls.source)
        cls.frames = decode(cls.source)
        cls.keys = [
            round(cls.index.to_seconds(cls.index.keyframe_pts(i)) * FPS)
            for i in range(len(cls.index.keyframe_dts))
        ]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def plan(self, ranges):
        times = [(Fraction(a, FPS), Fraction(b, FPS)) for a, b in ranges]
        return plan_export(self.index, times)

    def clips(self, ranges):
        return [clip for clip, _ in self.plan(ranges)]

    def frame_number(self, pts):
        return round(self.index.to_seconds(pts) * FPS)

    def check_export(self, ranges):
        """Export and check every frame is identical to the planned source frame."""
        clips = self.clips(ranges)
        output = self.folder / "out.mp4"
        SpliceEngine(self.index).export(clips, output, overwrite=True)
        result = decode(output)
        expected = [
            number
            for clip in clips
            for number in range(
                self.frame_number(clip.start_pts), self.frame_number(clip.end_pts)
            )
        ]
        self.assertEqual(len(result), len(expected))
        for position, ((time, image), number) in enumerate(zip(result, expected)):
            self.assertAlmostEqual(float(time), position / FPS, places=3)
            self.assertTrue(
                np.array_equal(image, self.frames[number][1]),
                f"output frame {position}, source {number}",
            )
        with av.open(str(output)) as container:
            audio = sum(f.samples for f in container.decode(audio=0)) / 48000
            self.assertEqual(container.streams.video[0].codec_context.codec_tag, "hvc1")
        self.assertLess(abs(audio - len(expected) / FPS), 0.045)
        self.assertFalse(list(self.folder.glob("*.partial")))
        return clips

    def test_source_has_open_gops(self):
        leading = [p for p in self.index.gop(1) if p.pts < self.index.keyframe_pts(1)]
        self.assertTrue(leading)

    def test_starts_snap_to_nearest_keyframe(self):
        a, b = self.keys[1], self.keys[4]
        clips = self.check_export([(a + 5, 160), (b - 5, 270)])
        self.assertEqual([self.frame_number(c.start_pts) for c in clips], [a, b])

    def test_end_around_keyframe(self):
        key = self.keys[3]
        for end in range(key - 3, key + 4):
            with self.subTest(end=end):
                clips = self.check_export([(self.keys[1], end), (0, 90)])
                self.assertLessEqual(abs(self.frame_number(clips[0].end_pts) - end), 4)

    def test_whole_file(self):
        self.check_export([(0, len(self.frames))])

    def test_adjacent_segments_are_merged(self):
        planned = self.plan([(0, 100), (100, 200), (250, 300)])
        self.assertEqual([numbers for _, numbers in planned], [[0, 1], [2]])

    def test_unremovable_gap_joins_clips(self):
        key = self.keys[2]
        ranges = [
            (self.keys[1], key + 10),
            (key + 15, key + 90),
            (key + 180, key + 240),
        ]
        planned = self.plan(ranges)
        self.assertEqual([numbers for _, numbers in planned], [[0, 1], [2]])
        self.check_export(ranges)

    def test_picture_number_collisions(self):
        # Picture numbers wrap at 256, so the keyframe at frame 300 is number 44.
        self.assertEqual(self.index.keyframe_poc(self.keys.index(300)), 44)
        self.check_export([(0, 45), (300, 380)])
        for end in (101, 104, 110):
            with self.subTest(end=end):
                self.check_export([(50, end), (300, 380), (100, 180)])

    def test_rejects_bad_ranges_and_existing_output(self):
        for bad in [(50, 50), (9000, 9100)]:
            with self.assertRaises(SpliceError):
                self.plan([bad])
        output = self.folder / "existing.mp4"
        output.write_bytes(b"keep")
        with self.assertRaises(SpliceError):
            SpliceEngine(self.index).export(self.clips([(0, 60)]), output)
        self.assertEqual(output.read_bytes(), b"keep")

    def test_cancel_leaves_no_files(self):
        output = self.folder / "cancelled.mp4"
        engine = SpliceEngine(self.index)
        engine.cancel()
        with self.assertRaises(SpliceCancelled):
            engine.export(self.clips([(20, 190)]), output)
        self.assertFalse(output.exists() or list(self.folder.glob("*.partial")))


if __name__ == "__main__":
    unittest.main()
