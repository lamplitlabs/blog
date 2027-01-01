"""python3 test_safe_edit.py"""
import os
import pathlib
import tempfile
import unittest

os.environ["SAFE_EDIT_STORE"] = tempfile.mkdtemp()
import safe_edit  # noqa: E402

START = b"import os\n\n\ndef one():\n    return 1\n\n\ndef two():\n    return 2\n"


class SafeEdit(unittest.TestCase):
    def setUp(self):
        self.path = pathlib.Path(tempfile.mkdtemp(), "f.py")
        self.path.write_bytes(START)
        self.path.chmod(0o755)
        self.v = safe_edit.read(self.path)

    def test_unchanged_file_is_saved(self):
        new = START.replace(b"return 1", b"return 10")
        self.assertEqual(safe_edit.write(self.path, new, self.v.version), "saved")
        self.assertEqual(self.path.read_bytes(), new)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o755)

    def test_both_changes_survive(self):
        self.path.write_bytes(START.replace(b"return 2", b"return 20"))
        new = START.replace(b"return 1", b"return 10")
        self.assertEqual(safe_edit.write(self.path, new, self.v.version), "merged")
        self.assertEqual(self.path.read_bytes(), new.replace(b"return 2", b"return 20"))

    def test_conflict_leaves_the_file_alone(self):
        other = START.replace(b"return 1", b"return 11")
        self.path.write_bytes(other)
        with self.assertRaises(safe_edit.Conflict) as caught:
            safe_edit.write(self.path, START.replace(b"return 1", b"return 10"), self.v.version)
        self.assertIn("<<<<<<<", str(caught.exception))
        self.assertEqual(self.path.read_bytes(), other)

    def test_sending_the_same_edit_twice_changes_nothing(self):
        new = START.replace(b"def two", b"def extra():\n    return 3\n\n\ndef two")
        safe_edit.write(self.path, new, self.v.version)
        self.assertEqual(safe_edit.write(self.path, new, self.v.version), "merged")
        self.assertEqual(self.path.read_bytes(), new)


if __name__ == "__main__":
    unittest.main()
