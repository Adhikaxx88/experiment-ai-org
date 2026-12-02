from pathlib import Path
import subprocess
import tempfile
import unittest
from uuid import UUID

from executor.worktrees import commit_worktree, create_worktree


SUBTASK = UUID("00000000-0000-0000-0000-000000000001")
BRANCH = f"subagent/{SUBTASK}"


def git(path: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(path), *args], text=True
    ).strip()


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        fixture = self.enterContext(
            tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        )
        self.repo = Path(fixture) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        hooks = Path(fixture) / "empty-hooks"
        hooks.mkdir()
        git(self.repo, "config", "core.hooksPath", str(hooks))
        git(self.repo, "config", "commit.gpgsign", "false")
        git(self.repo, "config", "user.name", "Fixture")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        (self.repo / "base.txt").write_text("base", encoding="utf-8")
        git(self.repo, "add", "base.txt")
        git(self.repo, "commit", "-m", "Base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.checkout = Path(fixture) / "subagent checkout"

    def check_commit(self, expected_base: str, main_tip: str):
        self.assertIn(
            f"worktree {self.checkout.resolve().as_posix()}",
            git(self.repo, "worktree", "list", "--porcelain").splitlines(),
        )
        self.assertEqual(git(self.checkout, "branch", "--show-current"), BRANCH)
        self.assertEqual(git(self.checkout, "rev-parse", "HEAD"), expected_base)
        (self.checkout / "result.txt").write_text("result", encoding="utf-8")
        (self.checkout / "unstaged.txt").write_text("unstaged", encoding="utf-8")
        git(self.checkout, "add", "result.txt")
        commit = commit_worktree(self.checkout, SUBTASK, "Complete subtask")
        self.assertEqual(git(self.checkout, "rev-parse", "HEAD"), commit)
        self.assertEqual(git(self.repo, "rev-parse", BRANCH), commit)
        self.assertEqual(git(self.repo, "rev-parse", f"{commit}^"), expected_base)
        self.assertEqual(git(self.repo, "show", f"{commit}:result.txt"), "result")
        self.assertEqual(git(self.checkout, "status", "--porcelain"), "?? unstaged.txt")
        self.assertEqual(git(self.repo, "rev-parse", "refs/heads/main"), main_tip)
        self.assertEqual(git(self.repo, "branch", "--show-current"), "main")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_no_dependency_uses_run_base(self):
        git(self.repo, "commit", "--allow-empty", "-m", "Advance main")
        advanced = git(self.repo, "rev-parse", "HEAD")
        create_worktree(self.repo, self.checkout, SUBTASK, self.base)
        self.check_commit(self.base, advanced)

    def test_one_passing_parent_uses_its_branch(self):
        git(self.repo, "switch", "-c", "passed-parent")
        (self.repo / "parent.txt").write_text("parent", encoding="utf-8")
        git(self.repo, "add", "parent.txt")
        git(self.repo, "commit", "-m", "Complete parent")
        parent = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "main")
        create_worktree(
            self.repo, self.checkout, SUBTASK, self.base, parent_branch="passed-parent"
        )
        self.assertEqual(
            (self.checkout / "parent.txt").read_text(encoding="utf-8"), "parent"
        )
        self.check_commit(parent, self.base)
        self.assertEqual(git(self.repo, "rev-parse", "refs/heads/passed-parent"), parent)

    def test_missing_parent_does_not_create_branch_or_checkout(self):
        git(self.repo, "tag", "passed-parent")
        with self.assertRaises(subprocess.CalledProcessError):
            create_worktree(
                self.repo, self.checkout, SUBTASK, self.base, parent_branch="passed-parent"
            )
        self.assertFalse(self.checkout.exists())
        self.assertEqual(git(self.repo, "branch", "--list", BRANCH), "")

    def test_existing_branch_is_not_reused(self):
        git(self.repo, "branch", BRANCH)
        with self.assertRaises(subprocess.CalledProcessError):
            create_worktree(self.repo, self.checkout, SUBTASK, self.base)
        self.assertFalse(self.checkout.exists())
        self.assertEqual(git(self.repo, "rev-parse", BRANCH), self.base)

    def test_commit_rejects_main_checkout(self):
        (self.repo / "result.txt").write_text("result", encoding="utf-8")
        git(self.repo, "add", "result.txt")
        with self.assertRaises(ValueError):
            commit_worktree(self.repo, SUBTASK, "Complete subtask")
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.base)
