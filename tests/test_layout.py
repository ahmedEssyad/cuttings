"""The code stays in small modules: no Python file of the package, the tests or the benchmarks over 300 lines."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDERS = ('cuttings', 'tests', 'benchmarks')
MAX_LINES = 300


def python_files():
    for folder in FOLDERS:
        for path, dirs, files in os.walk(os.path.join(ROOT, folder)):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for name in files:
                if name.endswith('.py'):
                    yield os.path.join(path, name)


class TestLayout(unittest.TestCase):

    def test_no_file_over_the_limit(self):
        too_long = []
        for path in python_files():
            with open(path, encoding='utf-8') as f:
                lines = sum(1 for _ in f)
            if lines > MAX_LINES:
                too_long.append('%s (%d lines)' % (os.path.relpath(path, ROOT), lines))
        self.assertEqual(too_long, [], 'split these modules by concern')

    def test_every_package_folder_has_an_init(self):
        for folder in FOLDERS[:2]:
            for path, dirs, files in os.walk(os.path.join(ROOT, folder)):
                dirs[:] = [d for d in dirs if d != '__pycache__']
                if any(name.endswith('.py') for name in files):
                    self.assertIn('__init__.py', files, os.path.relpath(path, ROOT))
