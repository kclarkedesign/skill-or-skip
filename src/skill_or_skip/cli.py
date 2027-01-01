# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""The `skill-or-skip` command: the scripts in scripts/, under one name.

    uvx skill-or-skip example                                    # a tests file to start from
    uvx skill-or-skip scan path/to/skill
    uvx skill-or-skip run --skill path/to/skill --tests my-skill.tests.json --out runs/first
    uvx skill-or-skip grade runs/first --judge codex:default
    uvx skill-or-skip report runs/first
"""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

from skill_or_skip import __version__

COMMANDS = {
    "example": "save a tests file to start from, then change the prompts to your own",
    "scan": "check a skill's files for anything risky, without running them",
    "run": "answer your prompts with and without the skill",
    "grade": "check the answers and have an AI judge compare each pair",
    "report": "build the web page with the blind test and the results",
}


def shared(name: str) -> Path:
    """scripts/ or examples/: inside the package once installed, at the top of the repo before that."""
    here = Path(__file__).resolve().parent
    installed = here / name
    return installed if installed.is_dir() else here.parents[1] / name


def example(args: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="skill-or-skip example", description=COMMANDS["example"])
    ap.add_argument("file", nargs="?", type=Path, default=Path("my-skill.tests.json"), help="where to save it (default: %(default)s)")
    target = ap.parse_args(args).file
    text = (shared("examples") / "anti-ai-writing.tests.json").read_text(encoding="utf-8")
    try:
        with target.open("x", encoding="utf-8", newline="\n") as f:  # "x" never overwrites
            f.write(text)
    except FileExistsError:
        print(f"{target} already exists, so it was left alone. Give another name: skill-or-skip example other.tests.json", file=sys.stderr)
        return 2
    print(f"Saved {target}. Change the prompts, the models and the judge to your own.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skill-or-skip", description="Test AI skills before you install them. By Kirk Clarke.",
        epilog="Add --help after a command to see its options.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for name, text in COMMANDS.items():
        commands.add_parser(name, help=text, add_help=False)  # each script has its own --help
    args, rest = parser.parse_known_args(argv)
    if args.command == "example":
        return example(rest)
    sys.path.insert(0, str(shared("scripts")))  # the scripts import each other by file name
    sys.argv = [f"skill-or-skip {args.command}", *rest]
    return importlib.import_module(args.command).main()
