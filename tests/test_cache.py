# Run from repo root: python -m unittest discover tests
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cache import Cache


def flip(data):
    return bytes(b ^ 1 for b in data)


class CacheTest(unittest.TestCase):
    def test_roundtrip_search_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "c.db")
            cache = Cache(path, flip, flip)
            cache.put("a", {"id": "1", "name": "d'ir_\n%", "parents": ["r"]})
            cache.put("a", {"id": "2", "name": "child", "parents": ["1"]})
            cache.set_info("a", root="r")
            cache.save()
            cache = Cache(path, flip, flip)
            self.assertEqual(cache.info("a"), {"root": "r"})
            self.assertEqual(len(cache.search("_")), 1)
            self.assertEqual(len(cache.search("ld chi")), 1)
            self.assertEqual(cache.search("child zzz"), [])
            cache.delete("a", "1")
            self.assertEqual(cache.search(""), [])

    def test_orphans(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Cache(os.path.join(folder, "c.db"), flip, flip)
            for number, parents in (("1", ["root"]), ("2", ["1"]), ("3", ["gone"]), ("4", [])):
                cache.put("a", {"id": number, "name": number, "parents": parents})
            self.assertEqual([i["id"] for i in cache.orphans("a", "root")], ["3", "4"])

    def test_location(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Cache(os.path.join(folder, "c.db"), flip, flip)
            cache.set_info("a", root="r")
            cache.put("a", {"id": "1", "name": "Bills", "parents": ["r"]})
            cache.put("a", {"id": "2", "name": "2026", "parents": ["1"]})
            cache.put("a", {"id": "3", "name": "Theirs"})
            self.assertEqual(cache.location("a", "2"), "My Drive/Bills/2026")
            self.assertEqual(cache.location("a", "r"), "My Drive")
            self.assertEqual(cache.location("a", "3"), "Shared with me/Theirs")
            self.assertEqual(cache.location("a", None), "Shared with me")


if __name__ == "__main__":
    unittest.main()
