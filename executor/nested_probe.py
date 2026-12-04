"""Focused T17-a proof with a counted local fake transport."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from contracts import Subtask
from gateway.transport import CompletionReceipt

from executor.fixture_provider import integration_response
from executor.integration import FixtureChecks, _checked_path, execute_fixture
from executor.integration_probe import configured_repo
from executor.quality_probe import command, run_python
from executor.runner import PassingParent
from executor.test_worktrees import git


NESTED = "src/calculator.py"
OPERATIONS = "from src.calculator import add; assert add(19, 23) == 42"
ZERO = (
    "from src.calculator import divide\n"
    "try:\n    divide(1, 0)\nexcept ZeroDivisionError:\n    pass\n"
    "else:\n    raise AssertionError('expected ZeroDivisionError')"
)
ADD = "def add(left, right):\n    return left + right\n"


class NestedFixtureTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(
            TemporaryDirectory(prefix="nested-fixture-", dir=Path(__file__).resolve().parent)
        )
        self.root = Path(scratch)
        self.repo, self.base = configured_repo(self.root)
        self.a = Subtask(uuid4(), uuid4(), "Add", OPERATIONS, "small", context=(NESTED,))
        self.calls = []

    def execute(self, task, name, *, parents=(), paths=(NESTED,), source=None, lint=None, done=None):
        checkout = self.root / name

        def fake(alias, messages, max_tokens):
            payload = json.loads(messages[0]["content"])
            self.calls.append((alias, payload))
            text = source() if callable(source) else source
            content = (integration_response(payload) if source is None
                       else {"files": {NESTED: text}, "summary": task.goal})
            return json.dumps(content), CompletionReceipt(
                f"fixture-{uuid4()}", 1, 1, 2, "openai/fixture-calculator-small"
            )

        def check(source):
            def run(path):
                response = run_python(path, source)
                return response.stderr if response.returncode else None
            return run

        build = check(
            "from pathlib import Path; source = Path('src/calculator.py').read_bytes(); "
            "compile(source, 'src/calculator.py', 'exec'); assert bytes([9]) not in source"
        )
        return execute_fixture(
            task, self.repo, checkout, self.base, transport=fake, allowed_files=paths, parents=parents,
            checks=FixtureChecks(lint or build, done or check(task.done_when), check(OPERATIONS)),
        )

    def test_a_and_b_commit_only_the_exact_nested_path(self):
        a = replace(
            self.a, goal="Expose the four calculator operations",
            done_when="from src.calculator import add, subtract, multiply, divide; "
                      "assert (add(6,2), subtract(6,2), multiply(6,2), divide(6,2)) == (8,4,12,3)",
        )
        first = self.execute(a, "A")
        self.assertEqual(first.quality.status, "passed")
        b = replace(self.a, id=uuid4(), goal="Reject division by zero", done_when=ZERO, depends_on=(self.a.id,))
        second = self.execute(
            b, "B",
            parents=(PassingParent(self.a.id, first.artifact.branch),),
        )
        self.assertEqual(second.quality.status, "passed")
        self.assertEqual(second.artifact.base, first.artifact.commit)
        for name, result in (("A", first), ("B", second)):
            self.assertEqual(result.quality.checks, ("patch_scope", "build_lint", "done_when", "regression"))
            self.assertEqual(result.artifact.changed_files, (NESTED,))
            self.assertEqual(git(self.repo, "diff-tree", "--no-commit-id", "--name-only",
                                 "-r", result.artifact.commit), NESTED)
            self.assertFalse((self.root / name / "calculator.py").exists())
            self.assertTrue((self.root / name / NESTED).is_file())
            print(f"{name}: {result.artifact.commit} changes {NESTED}")
        self.assertEqual(git(self.repo, "rev-parse", "main"), self.base)
        self.assertEqual(git(self.repo, "rev-parse", first.artifact.branch), first.artifact.commit)
        self.assertEqual([(alias, payload["context"], payload["allowed_files"])
                          for alias, payload in self.calls],
                         [("small", [NESTED], [NESTED])] * 2)
        self.assertFalse(list(self.root.glob("t14-check-*")))

        def tests(path):
            result = command(path, [sys.executable, "-B", "-m", "unittest", "test_calculator"])
            if result.returncode:
                return result.stderr
            self.assertIn("Ran 2 tests", result.stderr)
            return None

        c = replace(b, id=uuid4(), goal="Add passing calculator tests", tier="medium",
                    depends_on=(b.id,), context=(NESTED, "test_calculator.py"))
        third = self.execute(
            c, "C", paths=("test_calculator.py",), done=tests,
            parents=(PassingParent(b.id, second.artifact.branch),),
        )
        self.assertEqual(third.quality.status, "passed")
        self.assertEqual(third.artifact.base, second.artifact.commit)
        self.assertEqual(third.artifact.changed_files, ("test_calculator.py",))
        self.assertIn("from src.calculator import", (self.root / "C" / "test_calculator.py").read_text())
        self.assertFalse((self.root / "C" / "calculator.py").exists())
        self.assertEqual(self.calls[-1][0], "medium")
        print(f"C: {third.artifact.commit} changes only test_calculator.py")

    def test_rejects_root_context_alias_and_ambiguous_paths_pre_dispatch(self):
        with self.assertRaises(ValueError):
            self.execute(replace(self.a, context=("calculator.py",)), "alias", source=ADD)
        for path in ("src//calculator.py", "./src/calculator.py", "src/../calculator.py",
                     "src\\calculator.py", "Src/calculator.py", "src/other.py",
                     "/src/calculator.py", "src/calculator.py:stream"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.execute(replace(self.a, context=(path,)), "invalid", paths=(path,), source=ADD)
        self.assertFalse(self.calls)
        self.assertFalse((self.root / "alias").exists())
        self.assertFalse((self.root / "invalid").exists())

    def test_rejects_symlinked_parent_and_target_before_dispatch(self):
        outside = self.root / "outside"
        outside.mkdir()
        sentinel = outside / "calculator.py"
        sentinel.write_text("sentinel", encoding="utf-8")
        for name, relative, link in (
            ("parent-link", "src", outside),
            ("target-link", NESTED, sentinel),
        ):
            with self.subTest(name=name):
                git(self.repo, "switch", "--detach", self.base)
                target = self.repo / relative
                target.parent.mkdir(exist_ok=True)
                target.symlink_to(link, target_is_directory=link.is_dir())
                git(self.repo, "add", "--", relative)
                git(self.repo, "commit", "-m", name)
                linked = git(self.repo, "rev-parse", "HEAD")
                original, self.base = self.base, linked
                with self.assertRaisesRegex(ValueError, "symlink or reparse point"):
                    self.execute(replace(self.a, id=uuid4()), name, source=ADD)
                self.base = original
        self.assertFalse(self.calls)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "sentinel")

    def test_rejects_windows_reparse_metadata_and_case_ambiguous_directory(self):
        point = SimpleNamespace(
            st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT,
        )
        with patch.object(Path, "lstat", return_value=point):
            with self.assertRaisesRegex(ValueError, "reparse point"):
                _checked_path(Path("junction"), directory=True)
        (self.repo / "SRC").mkdir()
        (self.repo / "SRC" / "marker").write_text("keep", encoding="utf-8")
        git(self.repo, "add", "--", "SRC/marker")
        git(self.repo, "commit", "-m", "Add case-ambiguous directory")
        self.base = git(self.repo, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "ambiguous spelling"):
            self.execute(self.a, "ambiguous", source=ADD)
        self.assertFalse(self.calls)

    def test_rechecks_parent_after_transport_before_any_write(self):
        outside = self.root / "outside"
        outside.mkdir()

        def swap_parent():
            (self.root / "swapped" / "src").symlink_to(outside, target_is_directory=True)
            return ADD

        with self.assertRaisesRegex(ValueError, "symlink or reparse point"):
            self.execute(self.a, "swapped", source=swap_parent)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((outside / "calculator.py").exists())

    def test_retry_cleans_only_the_approved_nested_artifact(self):
        def source():
            return ADD + f"\n# candidate {len(self.calls)}\n"

        def lint(path):
            content = (path / NESTED).read_text(encoding="utf-8")
            sentinel = path / "src" / "unrelated.txt"
            if "# candidate 1" in content:
                sentinel.write_text("keep", encoding="utf-8")
                return "fixture retry"
            self.assertIn("# candidate 2", content)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
            return None

        result = self.execute(self.a, "retry", source=source, lint=lint)
        self.assertEqual(result.quality.status, "passed")
        self.assertEqual(result.quality.failures, ("build_lint: fixture retry",))
        self.assertEqual(result.artifact.changed_files, (NESTED,))
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(list(self.root.glob("t14-check-*")))


if __name__ == "__main__":
    unittest.main()
