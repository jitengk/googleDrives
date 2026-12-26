# Run from repo root: python -m unittest discover tests
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from chips import PALETTE, color_of


class ColorTest(unittest.TestCase):
    def test_colors_stay_with_owner(self):
        saved = {}
        first = color_of(saved, "A@x")
        self.assertNotEqual(color_of(saved, "b@x"), first)
        self.assertEqual(color_of(saved, "a@x"), first)
        for number in range(2, len(PALETTE) + 1):
            color_of(saved, "%d@x" % number)
        self.assertEqual(color_of(saved, "%d@x" % len(PALETTE)), PALETTE[0])


if __name__ == "__main__":
    unittest.main()
