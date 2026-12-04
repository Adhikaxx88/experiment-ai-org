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


def next_ready(tasks, passed_ids):
    return next((key for key, task in tasks if set(task.depends_on) <= passed_ids), None)


def promotion_allowed(*, owner_approved, tested_commit, integration_commit):
    return owner_approved and tested_commit is not None and tested_commit == integration_commit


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


@dataclass(frozen=True)
class Conflict:
    path: str
    left: str
    right: str
    left_check: str
    right_check: str


class Fixture:
    def __init__(self, path):
        self.path = path
        self.tasks = {}
        self.run_id = uuid4()
        self.tested = None
        self.failed_combined = None
        self.report = {}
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

    def seed_calculator(self, *, break_combined=False):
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
                if break_combined and outcome.key == "B" and path == "calculator.py":
                    source = source.replace("return a - b", "return a - b if a >= 0 else a + b")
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

    def seed_conflict(self):
        parent = self.tasks["A"]
        self.git("switch", "-c", "candidate-D", parent.commit)
        path = self.path / "calculator.py"
        source = path.read_text(encoding="utf-8")
        path.write_text(source.replace("a / b if b", "round(a / b, 2) if b"), encoding="utf-8")
        self.git("add", "--", "calculator.py")
        self.git("commit", "-m", "D")
        task = self.contracts.Subtask(
            uuid4(), self.run_id, "Round results to two decimals",
            "Check that divide(1, 3) returns 0.33.", "small",
            depends_on=(parent.task.id,), status="succeeded",
        )
        self.tasks["D"] = Branch(task, self.git("rev-parse", "HEAD"))

    def resolve_conflict(self, conflict, passes):
        quality = pinned("quality")
        self.attempts = []

        def propose(tier, attempt, feedback):
            self.attempts.append(tier)
            if passes and tier == "medium":
                source = conflict.left.replace("return a / b", "return round(a / b, 2)")
            else:
                source = conflict.right
            return quality.Candidate(source, f"Resolve {conflict.path} for both tasks")

        def build(candidate):
            try:
                compile(candidate.patch, conflict.path, "exec")
            except SyntaxError as error:
                return str(error)
            return None

        def check_candidate(candidate, check):
            loader = (
                "from types import ModuleType\n"
                "module = ModuleType('calculator')\n"
                "exec(sys.argv[1], vars(module))\n"
                "sys.modules['calculator'] = module\n"
            )
            result = self.python(loader + check, candidate.patch)
            if result.returncode:
                return (result.stdout + result.stderr).strip()
            return None

        def check_both(candidate):
            absent = "missing ZeroDivisionError"
            error = check_candidate(candidate, ZERO_CHECK)
            if error == absent:
                return f"{conflict.left_check} {error}"
            if error:
                raise RuntimeError(error)
            error = check_candidate(candidate, "from calculator import divide; assert divide(1, 3) == 0.33")
            if error:
                raise RuntimeError(f"{conflict.right_check} {error}")
            return None

        def regressions(candidate):
            error = check_candidate(candidate, "import unittest; unittest.main(module='test_calculator', argv=['fixture'])")
            if error:
                raise RuntimeError(error)
            return None

        checks = quality.QualityChecks(
            lambda candidate: None if conflict.path == "calculator.py" else "Unexpected path",
            build, check_both, regressions,
        )
        return quality.run_quality("small", None, propose, checks, None)

    def integrate(self, *, resolver_passes=None, excluded=()):
        self.tested = None
        self.failed_combined = None
        self.git("switch", "-C", "integration", self.base)
        batch = {}
        passed_ids = set()
        remaining = {key: item for key, item in self.tasks.items()
                     if item.task.status == "succeeded" and key not in excluded}
        while remaining:
            ready = next_ready(((key, item.task) for key, item in remaining.items()), passed_ids)
            if ready is None:
                break
            item = remaining.pop(ready)
            result = self.git_result("merge", "--no-edit", item.commit)
            if result.returncode:
                if (ready != "D" or resolver_passes is None or result.returncode != 1
                        or self.git("diff", "--name-only", "--diff-filter=U") != "calculator.py"):
                    raise RuntimeError(f"Unexpected merge error for {ready}: {result.stdout}{result.stderr}")
                path = "calculator.py"
                left = self.git("show", f":2:{path}")
                right = self.git("show", f":3:{path}")
                if (left != self.git("show", f'{batch["B"]}:{path}')
                        or right != self.git("show", f"{item.commit}:{path}")):
                    raise RuntimeError("Conflict index does not match fixture B and D")
                self.conflict = Conflict(
                    path, left, right, self.tasks["B"].task.done_when, item.task.done_when,
                )
                self.resolution = self.resolve_conflict(self.conflict, resolver_passes)
                if self.resolution.status == "new_task":
                    self.git("merge", "--abort")
                    self.report[ready] = "unresolved conflict"
                    continue
                if self.resolution.status != "passed":
                    raise RuntimeError(f"Unexpected resolver result: {self.resolution}")
                (self.path / path).write_text(self.resolution.candidate.patch + "\n", encoding="utf-8")
                self.git("add", "--", path)
                self.git("commit", "-m", "D resolved")
            batch[ready] = self.git("rev-parse", "HEAD")
            passed_ids.add(item.task.id)
        return batch

    def combined_test(self):
        self.tested = self.failed_combined = None
        head = self.git("rev-parse", "HEAD")
        result = self.python(
            "from calculator import add, subtract, multiply, divide\n"
            "assert (add(6, 2), subtract(6, 2), multiply(6, 2), divide(6, 2)) == (8, 4, 12, 3)\n"
            "if subtract(-6, 2) != -8:\n"
            "    print('combined regression: subtract(-6, 2) should be -8')\n"
            "    raise SystemExit(42)\n"
            "from pathlib import Path\n"
            "if Path('test_calculator.py').exists():\n"
            "    import unittest\n"
            "    unittest.main(module='test_calculator')\n"
        )
        if (result.returncode == 42 and not result.stderr
                and result.stdout.strip() == "combined regression: subtract(-6, 2) should be -8"):
            self.failed_combined = head
            return False
        if result.returncode:
            raise RuntimeError(f"combined test: {result.stdout}{result.stderr}")
        self.tested = head
        return True

    def bisect_failure(self, batch):
        """Bisect dependency-ordered prefixes of the single-regression fixture."""
        checkpoints = list(batch.items())
        if not checkpoints or self.failed_combined != checkpoints[-1][1]:
            raise ValueError("Bisection requires a failing combined test at the batch head")
        self.bisect_checks = []
        low, high = 0, len(checkpoints) - 1
        while low < high:
            mid = (low + high) // 2
            name, commit = checkpoints[mid]
            self.git("switch", "--detach", commit)
            passed = self.combined_test()
            self.bisect_checks.append((name, passed))
            if passed:
                low = mid + 1
            else:
                high = mid

        broken, _ = checkpoints[low]
        self.report = {broken: "combined regression"}
        blocked = {self.tasks[broken].task.id}
        for name, _ in checkpoints[low + 1:]:
            task = self.tasks[name].task
            if blocked.intersection(task.depends_on):
                self.report[name] = f"depends on {broken}"
                blocked.add(task.id)
        return self.integrate(excluded=self.report)


    def promote(self, *, owner_approved):
        head = self.git("rev-parse", "integration")
        if not promotion_allowed(owner_approved=owner_approved, tested_commit=self.tested,
                                 integration_commit=head) or any(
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
