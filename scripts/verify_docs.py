"""Validate the T00 document set, local links, task inventory and dates."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
EXPECTED = set("""
README roadmap architecture system-design system-flow folder-structure database
api-contracts ai-organization ai-governance subscription-gateway benchmark
development-guide testing deployment migration
""".split())


def anchors(text):
    for title in re.findall(r"^#+ (.+)$", text, re.M):
        yield re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")


def interval(label):
    day, month, year = label.split()
    days = day.split("–")
    return tuple(date(int(year), {"Des": 12, "Jan": 1, "Feb": 2}[month], int(v))
                 for v in [days[0], days[-1]])


def main():
    errors = []
    expected = {DOCS / (name + ".md") for name in EXPECTED}
    if set(DOCS.rglob("*.md")) != expected:
        errors.append("Expected the exact 16-file docs set")
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    for path in expected - {DOCS / "README.md"}:
        if "(" + path.name + ")" not in index:
            errors.append(f"Missing index entry for {path.name}")
    links = 0
    for page in ROOT.rglob("*.md"):
        if not page.is_file() or any(p in {".git", ".venv", "node_modules", "dist"}
                                     for p in page.relative_to(ROOT).parts):
            continue
        text = page.read_text(encoding="utf-8")
        if text.count("```") % 2:
            errors.append(f"Unbalanced fences in {page.name}")
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if link.startswith(("http:", "https:", "mailto:")):
                continue
            links += 1
            target, _, fragment = link.partition("#")
            file = (page.parent / target).resolve() if target else page
            if not file.is_relative_to(ROOT) or not file.exists():
                errors.append(f"{page.name} -> {link}")
            elif fragment and fragment not in anchors(file.read_text(encoding="utf-8")):
                errors.append(f"Unknown heading {page.name} -> {link}")
    schedule = (DOCS / "roadmap.md").read_text(encoding="utf-8")
    groups = defaultdict(list)
    for label, task, number in re.findall(
            r"^\| ([^|]+) \| \*\*(T\d\d)\.(\d+)\*\*", schedule, re.M):
        start, end = interval(label)
        if not (date(2026, 12, 12) <= start <= end <= date(2027, 2, 10)):
            errors.append(f"Invalid dates for {task}")
        if int(number) != len(groups[task]) + 1:
            errors.append(f"Invalid subtask order for {task}")
        groups[task].append((start, end))
    tasks = {f"T{i:02}" for i in range(25)}
    info = [line.split("|") for line in schedule.splitlines()
            if re.match(r"^\| \*\*T\d\d\*\* ·", line)]
    if (set(groups) != tasks or len(info) != 25 or sum(map(len, groups.values())) != 54
            or {cells[1][3:6] for cells in info} != tasks):
        errors.append("Invalid task inventory")
    else:
        if groups["T24"][-1][1] != date(2027, 2, 10):
            errors.append("Incorrect release target")
        for cells in info:
            task = cells[1][3:6]
            for a, b in re.findall(r"T(\d\d)(?:–T(\d\d))?", cells[4]):
                for num in range(int(a), int(b or a) + 1):
                    if max(y for x, y in groups[f"T{num:02}"]) >= min(x for x, y in groups[task]):
                        errors.append(f"Dependency T{num:02} overlaps {task}")
    if errors:
        sys.exit("\n".join(errors))
    print(f"OK: 16 documents, {links} local links, 25 tasks, 54 subtasks, dependencies and dates")


if __name__ == "__main__":
    main()
