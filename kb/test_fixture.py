"""Behavior checks for the fixture's embedding and Git evidence."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from kb.fixture import vector, verify_commit


class FixtureTests(unittest.TestCase):
    def test_vector_requires_three_finite_components(self):
        self.assertEqual(vector([1, 0, 0]), "[1,0,0]")
        for values in ([1, 0], [1, 0, float("nan")], [1, 0, float("inf")]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                vector(values)

    def test_commit_proof_detects_a_root_file_despite_nested_metadata(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                     "-c", "commit.gpgsign=false", *args], cwd=repo, text=True
                ).strip()

            git("init", "-q")
            git("-c", "core.hooksPath=.", "commit", "-qm", "base", "--allow-empty")
            base = git("rev-parse", "HEAD")
            (repo / "src").mkdir()
            (repo / "src/calculator.py").write_text("pass\n", encoding="utf-8")
            git("add", "--", "src/calculator.py")
            git("-c", "core.hooksPath=.", "commit", "-qm", "nested calculator")
            artifact = SimpleNamespace(commit=git("rev-parse", "HEAD"), base=base,
                                       changed_files=("src/calculator.py",))
            verify_commit(repo, artifact, base, ("src/calculator.py",))
            (repo / "calculator.py").write_text("pass\n", encoding="utf-8")
            git("add", "--", "calculator.py")
            git("-c", "core.hooksPath=.", "commit", "-q", "--amend", "--no-edit")
            artifact.commit = git("rev-parse", "HEAD")
            with self.assertRaisesRegex(AssertionError, "root calculator.py"):
                verify_commit(repo, artifact, base, ("src/calculator.py",))
