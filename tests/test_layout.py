# Run from repo root: python -m unittest discover tests
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import layout


def flip(data):
    return bytes(b ^ 1 for b in data)


class LayoutTest(unittest.TestCase):
    def test_save_load_and_bad_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "sub", "l.bin")
            self.assertEqual(layout.load(path, flip), {})
            layout.save(path, {"split": 300}, flip)
            self.assertEqual(layout.load(path, flip), {"split": 300})
            with open(path, "wb") as f:
                f.write(b"junk")
            self.assertEqual(layout.load(path, flip), {})

    def test_order(self):
        self.assertEqual(layout.arrange("abcd", ["c", "a"], str), ["c", "a", "b", "d"])
        self.assertEqual(layout.arrange("ba", None, str), ["b", "a"])
        self.assertEqual(layout.moved("abcd", {"a"}, "c", True), list("bcad"))
        self.assertEqual(layout.moved("abcd", {"c", "d"}, "a", False), list("cdab"))
        self.assertEqual(layout.moved("abc", {"b"}, "b", True), list("abc"))

    def test_fit(self):
        self.assertEqual(layout.fit("900x600+10+20", 1366, 768), "900x600+10+20")
        self.assertEqual(layout.fit("900x600+-8+-8", 1366, 768), "900x600+-8+-8")
        self.assertEqual(layout.fit("900x600+3000+900", 1366, 768), "900x600+0+0")
        self.assertIsNone(layout.fit("1x1+0+0", 1366, 768))
        self.assertIsNone(layout.fit(None, 1366, 768))


if __name__ == "__main__":
    unittest.main()
