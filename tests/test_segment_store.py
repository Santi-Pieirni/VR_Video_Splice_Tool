import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_app"))

from segment_store import load_segments, save_segments, set_aside, store_path


class SegmentStoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.video = self.folder / "Title_FISHEYE190_alpha.mp4"

    def test_round_trip(self):
        segments = [(1.25, 9.5), (4041.123456, 4041.7)]
        save_segments(self.video, segments)
        self.assertEqual(load_segments(self.video), segments)
        self.assertEqual(list(self.folder.iterdir()), [store_path(self.video)])

    def test_no_segments_leaves_no_file(self):
        self.assertEqual(load_segments(self.video), [])
        save_segments(self.video, [(1, 2)])
        save_segments(self.video, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_unreadable_files_are_rejected_and_kept(self):
        for text in (
            "not json",
            "[]",
            '{"version": 99, "segments": []}',
            '{"version": 1, "segments": [{"start": 5, "end": 2}]}',
            '{"version": 1, "segments": [{"start": 5}]}',
        ):
            with self.subTest(text=text):
                store_path(self.video).write_text(text)
                with self.assertRaises(ValueError):
                    load_segments(self.video)
        set_aside(self.video)
        self.assertEqual(load_segments(self.video), [])
        self.assertEqual(len(list(self.folder.glob("*.bad"))), 1)


if __name__ == "__main__":
    unittest.main()
