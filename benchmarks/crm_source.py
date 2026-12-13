"""Materialize only pinned CRM simulation and grading modules into a trusted directory."""
import argparse
from pathlib import Path
import subprocess

REVISION = "cdf4f2083b89acbe692a0a8fbf9fb840d5328029"
FILES = ("src/harness/models.py", "src/harness/grading.py", "src/harness/semantic_grader.py", "src/harness/llm/base.py", "src/harness/tools/registry.py",
         "src/harness/tools/environment.py", "src/harness/tools/state_validation.py",
         "LICENSE.txt", "NOTICE.txt") + tuple(
             f"src/harness/tools/domains/{name}.py" for name in
             ("canonical", "commerce", "csm", "customer_service", "integration", "payments", "sdr", "support"))


def materialize(checkout, output):
    for path in FILES:
        dest = output / path.removeprefix("src/")
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(subprocess.check_output(["git", "-C", str(checkout), "show", REVISION + ":" + path]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    materialize(args.checkout, args.output)
