from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from executor.test_worktrees import git
from executor.worktrees import ParentConflict, combine_parents


class CombinedBaseTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parent))
        self.root = Path(scratch)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.name", "Fixture")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        git(self.repo, "config", "commit.gpgsign", "false")
        hooks = self.root / "hooks"
        hooks.mkdir()
        git(self.repo, "config", "core.hooksPath", str(hooks))
        (self.repo / "base.txt").write_text("base\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "Base")
        self.base = git(self.repo, "rev-parse", "HEAD")

    def make_parent(self, branch, filename):
        git(self.repo, "switch", "-c", branch, self.base)
        (self.repo / filename).write_text(branch + "\n", encoding="utf-8")
        git(self.repo, "add", "--", filename)
        git(self.repo, "commit", "-m", branch)
        git(self.repo, "switch", "main")
        return git(self.repo, "rev-parse", branch)

    def snapshots(self):
        return (
            git(self.repo, "worktree", "list", "--porcelain"),
            git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)"),
            sorted(path.name for path in self.root.iterdir()),
        )

    def test_combines_parents_in_supplied_order_and_removes_temporary_state(self):
        second = self.make_parent("second", "second.txt")
        first = self.make_parent("first", "first.txt")
        before = self.snapshots()
        combined = combine_parents(self.repo, self.base, ("first", "second"), self.root)
        self.assertEqual(git(self.repo, "rev-parse", f"{combined}^2"), second)
        self.assertEqual(git(self.repo, "rev-parse", f"{combined}^1^2"), first)
        self.assertEqual(git(self.repo, "show", f"{combined}:first.txt"), "first")
        self.assertEqual(git(self.repo, "show", f"{combined}:second.txt"), "second")
        self.assertEqual(self.snapshots(), before)

    def test_conflict_reports_branch_and_paths_and_removes_temporary_state(self):
        self.make_parent("first", "base.txt")
        self.make_parent("second", "base.txt")
        before = self.snapshots()
        with self.assertRaises(ParentConflict) as caught:
            combine_parents(self.repo, self.base, ("first", "second"), self.root)
        self.assertEqual(caught.exception.branch, "second")
        self.assertEqual(caught.exception.paths, ("base.txt",))
        self.assertEqual(self.snapshots(), before)
