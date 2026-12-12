"""Offline regression checks for T00 boundaries and Git history."""
import csv
import importlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.init_env import initialize

ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_compatibility_points_to_the_same_module(self):
        for legacy, target in [
            ("executor.quality", "worker.evaluators.quality"),
            ("executor.worktrees", "worker.executor.worktrees"),
            ("merge.t19", "worker.release.integration"),
            ("orchestrator.runtime_settings", "worker.orchestrator.runtime_settings"),
        ]:
            with self.subTest(module=legacy):
                self.assertIs(importlib.import_module(legacy), importlib.import_module(target))

    def test_fixture_routes_are_not_part_of_the_backend(self):
        from tests.fixtures.routes import t18_fixture, t19_fixture
        self.assertTrue(issubclass(t19_fixture.Handler, t18_fixture.Handler))
        self.assertFalse(list((ROOT / "backend").rglob("*fixture*.py")))

    def test_init_does_not_rotate_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
            initialize(path)
            config = path / ".env"
            before = config.read_bytes()
            with self.assertRaises(FileExistsError):
                initialize(path)
            self.assertEqual(config.read_bytes(), before)
            if os.name == "posix":
                self.assertEqual(config.stat().st_mode & 0o077, 0)
            values = dict(line.split("=", 1) for line in before.decode().splitlines()
                          if "=" in line and not line.startswith("#"))
            keys = [values[k] for k in ("POSTGRES_PASSWORD", "NUSA_POSTGRES_PASSWORD",
                                        "LITELLM_MASTER_KEY", "LITELLM_SALT_KEY")]
            self.assertTrue(len(set(keys)) == 4 and all(len(v) >= 64 for v in keys))
            self.assertTrue(all(v.startswith("sk-") for v in keys[2:]))

    def test_fixture_pins_are_recorded_cherry_picks(self):
        with (ROOT / "archive/fixture-pins.csv").open(encoding="utf-8") as source:
            mappings = list(csv.DictReader(source))
        self.assertTrue(mappings)
        for row in mappings:
            log = subprocess.check_output(
                ["git", "show", "-s", "--format=%B", row["integrated_sha"]],
                cwd=ROOT, text=True)
            self.assertIn("cherry picked from commit " + row["historical_sha"], log)

    def test_migration_history_unchanged(self):
        original = subprocess.check_output(
            ["git", "rev-parse", "467ab01d1734b088565b75553873050bd9fb426c:migration/versions"],
            cwd=ROOT, text=True).strip()
        self.assertEqual(original, "2d7a2778e217f74d63b39d5ce571475418210ace")
        subprocess.run(["git", "diff", "--exit-code", "467ab01d1734b088565b75553873050bd9fb426c",
                        "--", "migration/versions/000[1-5]*"], cwd=ROOT, check=True)
