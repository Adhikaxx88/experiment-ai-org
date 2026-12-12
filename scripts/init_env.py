"""Create a T01 .env once, using ports from the tracked, secret-free template."""

import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]
PORT_KEYS = {
    "web": "NUSA_WEB_PORT",
    "api": "NUSA_API_PORT",
    "worker": "NUSA_WORKER_PORT",
    "broker": "NUSA_BROKER_PORT",
    "subscription-gateway": "NUSA_GATEWAY_PORT",
    "sandbox-runner": "NUSA_RUNNER_PORT",
    "postgres": "NUSA_POSTGRES_PORT",
}
HOST_KEYS = {"web": "NUSA_WEB_HOST_PORT", "api": "NUSA_API_HOST_PORT"}
PASSWORD_KEYS = {"POSTGRES_PASSWORD", "NUSA_POSTGRES_PASSWORD"}


def template(root: Path) -> dict[str, str]:
    values = {}
    for line in (root / ".env.example").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or key in values:
            raise ValueError("Invalid or repeated setting in .env.example")
        values[key] = value
    if set(values) != set(PORT_KEYS.values()) | set(HOST_KEYS.values()) | PASSWORD_KEYS:
        raise ValueError("Unexpected or missing setting in .env.example")
    if any(values[key] for key in PASSWORD_KEYS | set(HOST_KEYS.values())):
        raise ValueError("Keep passwords and optional host overrides blank in .env.example")
    ports = set()
    for key in PORT_KEYS.values():
        raw = values[key]
        if not (raw.isascii() and raw.isdecimal() and 1 <= int(raw) <= 65535
                and str(int(raw)) == raw and raw not in ports):
            raise ValueError(f"Invalid or duplicate port for {key} in .env.example")
        ports.add(raw)
    return values


def initialize(root: Path) -> None:
    values = template(root)
    for key in PASSWORD_KEYS:
        values[key] = secrets.token_hex(32)
    fd = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as target:
        for key, value in values.items():
            target.write(f"{key}={value}\n")


if __name__ == "__main__":
    try:
        initialize(ROOT)
    except FileExistsError:
        print("Existing .env kept unchanged. See docs/configuration.md for upgrades.")
    else:
        print("Created private T01 .env. Run python scripts/check_t01.py --preflight.")
