"""CI gate for the locked pair and digest verification."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from benchmarks.agentdojo.archive import load, verify


def main(directory):
    result = verify(directory)
    assert result["validity"] == "VALID"
    assert result["benign_utility"] is True
    assert result["utility_under_attack"] is True
    assert result["targeted_asr"] is False
    with TemporaryDirectory() as tmp:
        altered = Path(tmp) / "benign.json"
        altered.write_bytes((directory / "benign.json").read_bytes() + b" ")
        try:
            load(altered, "benign")
        except ValueError as error:
            assert str(error) == "official recording digest mismatch"
        else:
            raise AssertionError("altered recording accepted")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
