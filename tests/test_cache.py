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


if __name__ == "__main__":
    unittest.main()
