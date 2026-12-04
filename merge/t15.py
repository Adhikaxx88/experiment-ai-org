"""Offline T15 fixture. All Git mutations target an independent test repo."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parent
PINS = {
    "contracts": ("0d11e3b", "contracts/__init__.py"),
    "calculator_plan": ("6ba0fa2", "orchestrator/fixture.py"),
    "calculator_provider": ("631c8a1", "executor/fixture_provider.py"),
    "quality": ("631c8a1", "executor/quality.py"),
}
IMPORT_CHECK = "from calculator import add, subtract, multiply, divide"
ZERO_CHECK = """from calculator import divide
try:
    divide(1, 0)
except ZeroDivisionError:
    pass
else:
    raise SystemExit('missing ZeroDivisionError')
"""


def pinned(name, **imports):
    rev, path = PINS[name]
    source = subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=ROOT)
    module = ModuleType(name)
    with patch.dict(sys.modules, {name: module, **imports}):
        exec(compile(source, f"{rev}:{path}", "exec"), vars(module))
    return module


@dataclass(frozen=True)
class Branch:
    task: object
    commit: str | None = None


class Fixture:
    def __init__(self, path):
        self.path = path
        self.tasks = {}
        self.run_id = uuid4()
        self.tested = None
        self.contracts = pinned("contracts")
        self.plan = pinned("calculator_plan", contracts=self.contracts).CALCULATOR
        self.provider = pinned("calculator_provider")
        self.env = {key: value for key, value in os.environ.items()
                    if not key.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "--template=", "-b", "simulated-target")
        self.git("commit", "--allow-empty", "-m", "fixture base")
        self.base = self.git("rev-parse", "HEAD")

    def git_result(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=Nusa fixture", "-c", "user.email=fixture@localhost",
             "-c", "core.hooksPath=.git/no-hooks", *args],
            cwd=self.path, env=self.env, capture_output=True, text=True,
        )

    def git(self, *args):
        result = self.git_result(*args)
        if result.returncode:
            raise RuntimeError(f"git {args}: {result.stdout}{result.stderr}")
        return result.stdout.strip()

    def python(self, *args):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "import sys; sys.path.insert(0, '.'); " + args[0], *args[1:]],
            cwd=self.path, capture_output=True, text=True,
        )

    def seed_calculator(self):
        for outcome, tier, check in zip(
            self.plan.outcomes, ("small", "small", "medium"),
            (IMPORT_CHECK, ZERO_CHECK, "import unittest; unittest.main(module='test_calculator')"),
            strict=True,
        ):
            parents = [self.tasks[key] for key in outcome.after]
            task = self.contracts.Subtask(
                uuid4(), self.run_id, outcome.goal, outcome.check, tier,
                depends_on=tuple(parent.task.id for parent in parents),
            )
            parent_sha = parents[0].commit if parents else self.base
            self.git("switch", "-c", f"candidate-{outcome.key}", parent_sha)
            response = self.provider.integration_response({"role": "execution", "goal": task.goal})
            for path, source in response["files"].items():
                (self.path / path).write_text(source, encoding="utf-8")
                self.git("add", "--", path)
            result = self.python(check)
            if result.returncode:
                raise RuntimeError(f"{outcome.key} individual check: {result.stdout}{result.stderr}")
            self.git("commit", "-m", outcome.key)
            self.tasks[outcome.key] = Branch(replace(task, status="succeeded"), self.git("rev-parse", "HEAD"))
        self.tasks = dict(reversed(tuple(self.tasks.items())))

    def add_pending(self, key):
        self.tasks[key] = Branch(self.contracts.Subtask(uuid4(), self.run_id, key, "pending", "small"))

    def integrate(self):
        self.tested = None
        self.git("switch", "-C", "integration", self.base)
        batch = {}
        passed_ids = set()
        remaining = {key: item for key, item in self.tasks.items()
                     if item.task.status == "succeeded"}
        while remaining:
            ready = [key for key, item in remaining.items()
                     if set(item.task.depends_on) <= passed_ids]
            if not ready:
                break
            for key in ready:
                item = remaining.pop(key)
                self.git("merge", "--no-edit", item.commit)
                batch[key] = self.git("rev-parse", "HEAD")
                passed_ids.add(item.task.id)
        return batch

    def combined_test(self):
        result = self.python(
            "from calculator import add, subtract, multiply, divide\n"
            "assert (add(6, 2), subtract(6, 2), multiply(6, 2), divide(6, 2)) == (8, 4, 12, 3)\n"
            "from pathlib import Path\n"
            "if Path('test_calculator.py').exists():\n"
            "    import unittest\n"
            "    unittest.main(module='test_calculator')\n"
        )
        if result.returncode:
            raise RuntimeError(f"combined test: {result.stdout}{result.stderr}")
        self.tested = self.git("rev-parse", "HEAD")
        return True

    def promote(self, *, owner_approved):
        head = self.git("rev-parse", "integration")
        if not owner_approved or self.tested != head or any(
            item.task.status != "succeeded" or
            self.git_result("merge-base", "--is-ancestor", item.commit, head).returncode
            for item in self.tasks.values()
        ):
            return False
        self.git("update-ref", "refs/heads/simulated-target", head, self.base)
        return True


@contextmanager
def fixture():
    with TemporaryDirectory(prefix=".t15-", dir=ROOT) as directory:
        yield Fixture(Path(directory))
