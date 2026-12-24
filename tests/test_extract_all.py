"""Checks of the script that runs all extractors; no game image needed."""
import os
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import extract_2d                                              # noqa: E402
import extract_all                                             # noqa: E402


class ExtractAll(unittest.TestCase):
    def test_every_step_has_a_script(self):
        for command in extract_all.commands('a.nds', 'out', True):
            self.assertTrue(os.path.exists(command[1]))
            self.assertEqual('--previews' in command,
                             command[1].endswith('extract_3d.py'))

    def test_pictures_next_to_the_unpacked_file(self):
        with tempfile.TemporaryDirectory() as home:
            where = pathlib.Path(home) / 'menu.NCER'
            where.write_bytes(b'x')
            place = extract_2d.Job.folder(None, where, 'cells')
            self.assertTrue(place.is_dir())
            self.assertEqual(where.read_bytes(), b'x')

    def test_zip(self):
        with tempfile.TemporaryDirectory() as home:
            inside = os.path.join(home, 'assets', 'data')
            os.makedirs(inside)
            with open(os.path.join(inside, 'a.txt'), 'w') as out:
                out.write('hello')
            target = os.path.join(home, 'zips', 'us.zip')
            extract_all.pack(os.path.join(home, 'assets'), target)
            with zipfile.ZipFile(target) as made:
                self.assertEqual(made.namelist(), ['us/data/a.txt'])
                self.assertEqual(made.read('us/data/a.txt'), b'hello')


if __name__ == '__main__':
    unittest.main()
