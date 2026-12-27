import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engine import choose_nup, unique_output


class PlanningTests(unittest.TestCase):
    def test_balanced_readable(self):
        self.assertEqual(choose_nup(10.56, 'balanced'), 1)  # 7.5 pt floor
        self.assertEqual(choose_nup(12, 'balanced'), 2)

    def test_small_type_never_shrunk_below_floor(self):
        self.assertEqual(choose_nup(8, 'balanced'), 1)

    def test_extreme_still_has_readability_floor(self):
        self.assertEqual(choose_nup(14, 'compact'), 4)
        self.assertEqual(choose_nup(8, 'compact'), 1)

    def test_output_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/'答案.pdf'
            source.write_bytes(b'original')
            destination = unique_output(source, Path(folder))
            self.assertNotEqual(source, destination)
            destination.write_bytes(b'existing output')
            self.assertNotEqual(destination, unique_output(source, Path(folder)))

    def test_default_output_is_source_folder(self):
        source = Path(tempfile.gettempdir())/'文件夹'/'答案.pdf'
        self.assertEqual(unique_output(source).parent, source.parent)


if __name__ == '__main__':
    unittest.main()
