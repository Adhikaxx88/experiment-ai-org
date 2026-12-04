import importlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from merge.t19 import merge_artifacts, nested_calculator_check


ROOT = Path(__file__).resolve().parent
PINS = {
    "contracts": "0d11e3b93eed725bd6ca70b21d64a0f0a2a58274",
    "executor": "88eabbad0eecd598bdd999e24e187e08d7e85f54",
    "gateway": "70d186167e2acfa7f3c777f09a0d71c4adba62b1",
}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


class ArtifactMergeTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory(prefix=".t19-test-", dir=ROOT))
        self.root = Path(scratch)
        snapshot = self.root / "inputs"
        for folder, sha in PINS.items():
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", sha, folder], cwd=ROOT.parent,
            )
            with ZipFile(BytesIO(archive)) as source:
                source.extractall(snapshot)
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(snapshot), *sys.path]))
        def unexpected_model(*args, **kwargs):
            self.fail("The scripted Executor must not construct a live model")

        for module_name, symbol in (("deepagents", "create_deep_agent"),
                                    ("deepagents.backends", "StateBackend"),
                                    ("langchain_openai", "ChatOpenAI")):
            module = ModuleType(module_name)
            setattr(module, symbol, unexpected_model)
            sys.modules[module_name] = module

        self.executor = importlib.import_module("executor.integration")
        self.provider = importlib.import_module("executor.fixture_provider")
        self.receipt = importlib.import_module("gateway.transport").CompletionReceipt
        self.subtask = importlib.import_module("contracts").Subtask

        self.repo = self.root / "calculator"
        self.repo.mkdir()
        git(self.repo, "init", "--template=", "-b", "fixture-base")
        for option, value in (("user.name", "Fixture"), ("user.email", "fixture@localhost"),
                              ("commit.gpgsign", "false"), ("core.hooksPath", ".git/no-hooks")):
            git(self.repo, "config", option, value)
        git(self.repo, "commit", "--allow-empty", "-m", "run base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "branch", "simulated-target")
        self.run_id = uuid4()

    def run_calculator(self, broken=False):
        self.tasks, self.passing = [], {}
        parents = ()
        calculator = "src/calculator.py"
        cases = (
            ("Expose the four calculator operations", calculator,
             "from src.calculator import add, subtract, multiply, divide"),
            ("Reject division by zero", calculator,
             "from src.calculator import divide\ntry:\n    divide(1, 0)\nexcept ZeroDivisionError:\n    pass\nelse:\n    raise AssertionError('zero')"),
            ("Add passing calculator tests", "test_calculator.py",
             "import unittest; unittest.main(module='test_calculator')"),
        )

        def transport(alias, messages, maximum):
            payload = json.loads(messages[0]["content"])
            response = self.provider.integration_response(payload)
            if broken and payload["goal"] == cases[1][0]:
                source = response["files"][calculator]
                response["files"][calculator] = source.replace(
                    "return a - b", "return a - b if a >= 0 else a + b",
                )
            return json.dumps(response), self.receipt(str(uuid4()), 1, 1, 2, alias)

        def check(checkout):
            run = subprocess.run([sys.executable, "-B", "-c", source], cwd=checkout,
                                 capture_output=True, text=True)
            return (run.stdout + run.stderr) if run.returncode else None

        for goal, path, source in cases:
            task = self.subtask(uuid4(), self.run_id, goal, goal, "small",
                                tuple(p.subtask_id for p in parents),
                                tuple(dict.fromkeys((calculator, path))))
            checks = self.executor.FixtureChecks(lambda _: None, check, lambda _: None)
            result = self.executor.execute_fixture(
                task, self.repo, self.root / str(task.id), self.base,
                transport=transport, allowed_files=(path,), checks=checks, parents=parents,
            )
            self.assertEqual(result.quality.status, "passed", result.quality)
            self.assertIsInstance(result.artifact, self.executor.Artifact)
            self.tasks.append(task)
            self.passing[task.id] = result.artifact
            parents = (self.executor.PassingParent(task.id, result.artifact.branch),)

    def merge(self, **kwargs):
        return merge_artifacts(self.repo, self.base, reversed(self.tasks), self.passing, **kwargs)

    def test_integrates_actual_artifacts_and_requires_approval(self):
        self.run_calculator()
        worktrees = git(self.repo, "worktree", "list", "--porcelain")
        checked = []

        def check(checkout):
            checked.append((checkout, git(checkout, "rev-parse", "HEAD")))
            self.assertTrue((checkout / "src" / "calculator.py").is_file())
            return nested_calculator_check(checkout)

        result = self.merge(combined_check=check)
        expected_tip = self.passing[self.tasks[-1].id].commit
        self.assertEqual(result.status, "passed", result.detail)
        self.assertEqual(result.order, tuple(task.id for task in self.tasks))
        self.assertEqual(result.integration_commit, expected_tip)
        self.assertEqual(result.tested_commit, expected_tip)
        self.assertEqual(checked[0][1], expected_tip)
        self.assertFalse(checked[0][0].exists())
        self.assertFalse(result.promoted)
        self.assertEqual(git(self.repo, "rev-parse", "simulated-target"), self.base)
        promoted = self.merge(owner_approved=True)
        self.assertTrue(promoted.promoted)
        self.assertEqual(git(self.repo, "rev-parse", "simulated-target"), expected_tip)
        self.assertEqual(git(self.repo, "rev-parse", "fixture-base"), self.base)
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain"), worktrees)

    def test_rejects_missing_artifact_and_a_moved_tip_without_checking(self):
        self.run_calculator()
        task = self.tasks[-1]
        artifact = self.passing.pop(task.id)

        def no_check(checkout):
            self.fail("Incomplete or invalid artifacts reached the combined check")

        incomplete = self.merge(combined_check=no_check, owner_approved=True)
        self.assertEqual(incomplete.status, "incomplete")
        self.assertFalse(incomplete.promoted)
        self.passing[task.id] = artifact
        git(self.root / str(task.id), "commit", "--allow-empty", "-m", "Move artifact tip")
        stale = self.merge(combined_check=no_check, owner_approved=True)
        self.assertEqual(stale.status, "invalid_artifact")
        self.assertFalse(stale.promoted)
        self.assertEqual(git(self.repo, "rev-parse", "simulated-target"), self.base)

    def test_actual_combined_failure_cannot_promote(self):
        self.run_calculator(broken=True)
        worktrees = git(self.repo, "worktree", "list", "--porcelain")
        result = self.merge(owner_approved=True)
        self.assertEqual(result.status, "combined_failed", result.detail)
        self.assertIn("negative subtraction", result.detail)
        self.assertEqual(result.integration_commit, self.passing[self.tasks[-1].id].commit)
        self.assertIsNone(result.tested_commit)
        self.assertFalse(result.promoted)
        self.assertEqual(git(self.repo, "rev-parse", "simulated-target"), self.base)
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain"), worktrees)
