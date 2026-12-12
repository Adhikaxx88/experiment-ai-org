"""Run isolated offline suites from the repository root, even after a failure."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUITES = (
    "executor.test_combined_base",
    "executor.test_execution_budget",
    "executor.test_quality",
    "executor.test_worktrees",
    "kb.test_fixture",
    "kb.test_runtime_web",
    "kb.test_web_fixture",
    "orchestrator.test_fixture",
    "merge.test_t15",
    "merge.test_t19",
    "control.test_t16",
    "tests.subscription_gateway.test_server",
    "tests.subscription_gateway.test_integration",
    "tests.test_layout",
)


def main():
    failed = []
    for suite in SUITES:
        print(suite, flush=True)
        result = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", suite], cwd=ROOT
        )
        if result.returncode:
            failed.append(suite)
    print(f"{len(SUITES) - len(failed)}/{len(SUITES)} suites passed")
    if failed:
        print("Failed:", ", ".join(failed))
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
