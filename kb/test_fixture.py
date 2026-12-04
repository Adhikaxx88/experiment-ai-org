"""Behavior checks for the fixture's embedding and handoff boundaries."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from kb.fixture import handoff, vector


class FixtureTests(unittest.TestCase):
    def test_vector_requires_three_finite_components(self):
        self.assertEqual(vector([1, 0, 0]), "[1,0,0]")
        for values in ([1, 0], [1, 0, float("nan")], [1, 0, float("inf")]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                vector(values)

    def test_handoff_runs_nested_calculator(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = handoff(root, b"def add(a, b):\n    return a + b\n")
            self.assertEqual(path.relative_to(root).as_posix(), "src/calculator.py")
            subprocess.run([sys.executable, "-B", "-c",
                            "from src.calculator import add; assert add(2, 3) == 5"],
                           cwd=root, check=True)
