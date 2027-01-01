#!/usr/bin/env python3
# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""Everything that should pass before a change is merged: python3 scripts/check.py. No model is called.

1. selftest.py passes.
2. Every .json file parses.
3. No published file holds a real home-folder path or something shaped like a key.
4. Each video's report.html matches what report.py makes from its results.json.
5. Every script starts with the copyright and license lines, and SKILL.md and WINDOWS.md carry the copyright line.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import report  # noqa: E402

# "you" and "<you>" are the placeholders the docs use.
PRIVATE = re.compile(r"(?:[A-Za-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)|/home/|/Users/)(?!you\b|<you>)[\w.-]+"
                     r"|\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bAIza[\w-]{30,}")


def files() -> list[Path]:
    skip = {".git", "__pycache__", "runs", "skill-or-skip-runs", "dist", ".venv"}
    return [p for p in sorted(ROOT.rglob("*")) if p.is_file() and not skip & set(p.relative_to(ROOT).parts)]


def main() -> int:
    problems = []
    for path in files():
        name = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix in {".py", ".ps1", ".sh"} and not all(s in text[:400] for s in ("Kirk Clarke", "Copyright (c)", "SPDX-License-Identifier: MIT")):
            problems.append(f"{name}: missing the copyright and license lines at the top")
        if name in {"SKILL.md", "WINDOWS.md"} and "Copyright (c) 2026 Kirk Clarke" not in text:
            problems.append(f"{name}: missing the copyright line")
        if path.suffix == ".json":
            try:
                json.loads(text)
            except ValueError as e:
                problems.append(f"{name}: not valid JSON ({e})")
        problems += [f"{name}:{n}: looks private: {m.group(0)[:12]}..." for n, line in enumerate(text.splitlines(), 1)
                     for m in PRIVATE.finditer(line)]
    for page in sorted(ROOT.glob("videos/*/*/report.html")):
        made = report.build_page(json.loads((page.parent / "results.json").read_text(encoding="utf-8")))
        if made != page.read_text(encoding="utf-8"):
            problems.append(f"{page.relative_to(ROOT).as_posix()}: out of date, run: python3 scripts/report.py {page.parent.relative_to(ROOT).as_posix()}")
    print("\n".join(problems) or "Files: ok")
    tests = subprocess.run([sys.executable, str(ROOT / "scripts" / "selftest.py")])
    return 1 if problems or tests.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
