import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.models import Project
from backend.project_repos import ProjectRepoError, resolve_project_repo


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


class ProjectReposTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.scratch = Path(scratch)
        self.root = self.scratch / "products"
        self.root.mkdir()
        self.env = self.enterContext(patch.dict(os.environ, {
            "NUSA_PROJECT_REPO_ROOT": str(self.root),
        }))
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Project.__table__.create(engine)
        self.session = self.enterContext(Session(engine))

    def repo(self, path):
        path.mkdir()
        git(path, "init", "-q")
        return path

    def register(self, path):
        project_id = uuid4()
        self.session.add(Project(id=project_id, name=str(project_id), repo_path=str(path)))
        self.session.flush()
        return project_id

    def test_two_projects_and_alternate_operator_root(self):
        first = self.repo(self.root / "first")
        second = self.repo(self.root / "second")
        first_id, second_id = self.register(first), self.register("second")
        self.assertEqual(resolve_project_repo(self.session, first_id), first.resolve())
        self.assertEqual(resolve_project_repo(self.session, second_id), second.resolve())

        alternate = self.scratch / "alternate"
        alternate.mkdir()
        relocated = self.repo(alternate / "second")
        self.env["NUSA_PROJECT_REPO_ROOT"] = str(alternate)
        self.assertEqual(resolve_project_repo(self.session, second_id), relocated.resolve())
        with self.assertRaises(ProjectRepoError):
            resolve_project_repo(self.session, first_id)

    def test_non_coding_project_has_no_checkout(self):
        project = Project(id=uuid4(), name="customer-ops", repo_path=None)
        self.session.add(project)
        self.session.flush()
        with self.assertRaisesRegex(ProjectRepoError, "no registered repository"):
            resolve_project_repo(self.session, project.id)

    def test_blocks_unregistered_missing_outside_and_non_repo_paths(self):
        outside = self.repo(self.scratch / "outside")
        nested = self.repo(self.root / "parent") / "nested"
        nested.mkdir()
        for project_id in (uuid4(), self.register("missing"), self.register(outside),
                           self.register("../outside"), self.register(nested), self.register(".")):
            with self.subTest(project_id=project_id), self.assertRaises(ProjectRepoError):
                resolve_project_repo(self.session, project_id)

    def test_blocks_symlink_escape(self):
        outside = self.repo(self.scratch / "outside")
        shortcut = self.root / "escape"
        try:
            shortcut.symlink_to(outside, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Cannot create directory symlink: {error}")
        with self.assertRaises(ProjectRepoError):
            resolve_project_repo(self.session, self.register(shortcut))

    def test_blocks_development_checkout_even_inside_root(self):
        checkout = Path(__file__).resolve().parents[1]
        self.env["NUSA_PROJECT_REPO_ROOT"] = str(checkout.parent)
        with self.assertRaises(ProjectRepoError):
            resolve_project_repo(self.session, self.register(checkout))

    def test_blocks_git_metadata_outside_root(self):
        checkout = self.root / "redirect"
        checkout.mkdir()
        git(checkout, "init", "-q", "--separate-git-dir", str(self.scratch / "metadata"))
        with self.assertRaisesRegex(ProjectRepoError, "Git metadata"):
            resolve_project_repo(self.session, self.register(checkout))

    def test_blocks_another_worktree_of_the_development_repo(self):
        primary = self.repo(self.root / "development")
        git(primary, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "--allow-empty", "-qm", "seed development")
        linked = self.root / "linked"
        git(primary, "worktree", "add", "-q", "--detach", str(linked))
        with patch("backend.project_repos.DEVELOPMENT_CHECKOUT", linked.resolve()):
            with self.assertRaisesRegex(ProjectRepoError, "development repository"):
                resolve_project_repo(self.session, self.register(primary))
