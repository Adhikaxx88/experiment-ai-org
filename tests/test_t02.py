import json
from pathlib import Path
import unittest
from typing import get_type_hints

from worker.contracts import generated, validate

HERE = Path(__file__).with_name("t02")
RECORDS = json.loads((HERE / "records.json").read_text())
INVALID = json.loads((HERE / "invalid.json").read_text())


class Contracts(unittest.TestCase):
    def test_records(self):
        for name, value in RECORDS.items():
            with self.subTest(name=name):
                validate(name, value)
                self.assertEqual(get_type_hints(getattr(generated, name)).keys(), value.keys())

    def test_closed_records(self):
        for name, value in RECORDS.items():
            for key in value:
                with self.subTest(name=name, key=key), self.assertRaises(ValueError):
                    validate(name, {k: v for k, v in value.items() if k != key})
            for patch in ({"schema_version": "2.0"}, {"oracle": "private"}, {"answer_key": "private"}):
                with self.assertRaises(ValueError):
                    validate(name, value | patch)

    def test_bad_inputs(self):
        for name, patch in INVALID:
            with self.subTest(name=name, patch=patch), self.assertRaises(ValueError):
                validate(name, RECORDS[name] | patch)
