# Run from repo root: python -m unittest discover tests
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APPDATA", tempfile.gettempdir())
import gdrive_app as app


class ColumnTest(unittest.TestCase):
    def test_each_value_is_under_its_column(self):
        item = {"name": "a.txt", "mimeType": "text/plain", "size": "10",
                "owners": [{"emailAddress": "a@x"}]}
        cells = dict(zip(app.COLUMNS, app.row_values(item, "Name")))
        self.assertEqual(cells, {"type": "Text", "size": "10.0 B", "match": "Name",
                                 "owner": "a@x"})


if __name__ == "__main__":
    unittest.main()
