"""Run the backend suite in parallel groups of files. Standard library only.

    backend/.venv/bin/python scripts/test_backend.py [--jobs N] [pytest arguments]

Every group is its own pytest process. conftest.py gives each process its own temporary database, so
groups cannot see each other. Every test file under tests/ is in exactly one group, and a group that
fails, crashes or passes nothing fails the run. CI, check.ps1 and dev.sh all use this script.
"""

import argparse
import os
import re
import subprocess
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
# The same groups on every computer. More than run at once, so that nobody waits for one long group.
GROUPS = 12


def split(files: list[str], groups: int) -> list[list[str]]:
    """By a fixed hash of the name, so that editing one file never moves another.

    Files of one group share a database, and some tests see rows that an earlier file left. So
    each group keeps pytest's own order: a file runs after fewer others than before, never after
    new ones.
    """
    result: list[list[str]] = [[] for _ in range(groups)]
    for name in sorted(files):
        result[zlib.crc32(name.encode()) % groups].append(name)
    return [group for group in result if group]


def count(output: str, word: str) -> int:
    summary = output.strip().splitlines()[-1] if output.strip() else ""
    found = re.search(rf"(\d+) {word}", summary)
    return int(found[1]) if found else 0


def run(group: list[str], extra: list[str]) -> tuple[int, str, float]:
    started = time.perf_counter()
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *extra, *group],
        cwd=BACKEND,
        env={**os.environ, "PYTHONUTF8": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    return done.returncode, done.stdout, time.perf_counter() - started


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    options, extra = parser.parse_known_args()
    tests = BACKEND / "tests"
    files = {p.relative_to(BACKEND).as_posix()  # pytest's own two patterns
             for pattern in ("test_*.py", "*_test.py") for p in tests.rglob(pattern)}
    groups = split(sorted(files), GROUPS)
    with ThreadPoolExecutor(max_workers=max(1, options.jobs)) as pool:
        results = list(pool.map(lambda group: run(group, extra), groups))
    failed = not results
    totals = dict.fromkeys(("passed", "failed", "skipped", "xfailed", "errors?"), 0)
    for number, (code, output, seconds) in enumerate(results, 1):
        summary = output.strip().splitlines()[-1] if output.strip() else "no output"
        print(f"group {number}: exit {code}, {seconds:.0f}s, {summary}")
        # Exit code 0 without a summary: something ended pytest before its tests did.
        good = code == 0 and count(output, "passed") > 0
        failed = failed or not good
        if not good:
            print(output)
        for word in totals:
            totals[word] += count(output, word)
    print(", ".join(f"{n} {word.rstrip('?')}" for word, n in totals.items() if n or word == "passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
