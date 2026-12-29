import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_app"))

from projection import EQUIRECTANGULAR, detect_lens


class DetectLensTest(unittest.TestCase):
    def test_known_tags(self):
        for name, expected in {
            "Studio_Title_4000p_12345_FISHEYE190_alpha.mp4": 190,
            "Spliced_2_Title_fisheye190_alpha.mp4": 190,
            "Title_MKX200_alpha.mp4": 200,
            "Title_VRCA220.mp4": 220,
            "Title_fisheye.mp4": 180,
            "Title_180_LR.mp4": EQUIRECTANGULAR,
            "Title_180x180_3dh.mp4": EQUIRECTANGULAR,
            "Title_1800p.mp4": None,
            "holiday.mp4": None,
        }.items():
            with self.subTest(name=name):
                self.assertEqual(detect_lens(name), expected)


if __name__ == "__main__":
    unittest.main()
