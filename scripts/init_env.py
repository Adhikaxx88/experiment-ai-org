"""Create the local .env once. Never rotate existing credentials implicitly."""
from pathlib import Path
import os
import secrets

ROOT = Path(__file__).resolve().parents[1]


def initialize(root: Path) -> None:
    lines = (root / ".env.example").read_text(encoding="utf-8").splitlines()
    prefixes = dict(POSTGRES_PASSWORD="", NUSA_POSTGRES_PASSWORD="",
                    LITELLM_MASTER_KEY="sk-", LITELLM_SALT_KEY="sk-")
    for i, line in enumerate(lines):
        key, separator, value = line.partition("=")
        if separator and key in prefixes and not value:
            lines[i] += prefixes.pop(key) + secrets.token_hex(32)
    if prefixes:
        raise ValueError("Check the four blank credential fields in .env.example")
    fd = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as target:
        target.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    try:
        initialize(ROOT)
    except FileExistsError:
        print("Existing .env kept unchanged. Check it against .env.example.")
    else:
        print("Created private .env for the local baseline.")
