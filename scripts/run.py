#!/usr/bin/env python3
# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""Run every test case on every model, with and without the skill.

Usage:
  run.py --skill path/to/skill --tests tests.json [--models claude-code:haiku openai:gpt-6.3-sol ...]
         [--repeats 2] [--no-forced] [--out dir] [--i-read-it]

Claude Code models run three ways: without the skill, with it installed (Claude decides
whether to use it), and "forced" (the prompt names the skill). Other routes always load the
skill, so they run without/with only.

Writes <out>/results.json. grade.py and report.py read it from there.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from providers import ProviderError, ask, missing_setup, register_commands, split_ref  # noqa: E402
from scan import scan  # noqa: E402

_print_lock = threading.Lock()
WORKERS = 4  # enough to finish a 3-case, 4-model run in a couple of minutes without tripping rate limits


def skill_body(skill_dir: Path) -> str:
    """SKILL.md plus any reference files it ships, as one block of text for API system prompts."""
    parts = []
    for path in sorted(skill_dir.rglob("*.md")):
        if ".git" in path.parts:
            continue
        rel = path.relative_to(skill_dir)
        parts.append(path.read_text(encoding="utf-8", errors="replace") if rel.name == "SKILL.md" else f"\n\n# File: {rel}\n\n{path.read_text(encoding='utf-8', errors='replace')}")
    if not parts:
        raise SystemExit(f"no markdown files in {skill_dir}")
    return "".join(parts)


def source_of(skill_dir: Path) -> dict:
    """Which commit was tested, so a re-run months later compares like with like.

    A COMMIT.txt is something someone wrote on purpose to say where a copied skill came from, so it beats a git repository
    that merely encloses the copy (a lab folder is not the skill's source). A skill that has its own .git is asked directly."""
    if not (skill_dir / ".git").exists() and (note := commit_file(skill_dir)):
        return note
    try:
        sha = subprocess.run(["git", "-C", str(skill_dir), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        url = subprocess.run(["git", "-C", str(skill_dir), "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
        return {"commit": sha, "remote": url}
    except (subprocess.CalledProcessError, FileNotFoundError):
        return commit_file(skill_dir)


def commit_file(skill_dir: Path) -> dict:
    """A copied skill has no .git, so its commit lives in a COMMIT.txt (in the folder or up to two parents):
    the 40-character commit on one line, optionally the repo URL on another."""
    folder = skill_dir.resolve()
    for _ in range(3):
        note = folder / "COMMIT.txt"
        if note.is_file():
            text = note.read_text(encoding="utf-8", errors="replace")
            sha = re.search(r"\b[0-9a-f]{40}\b", text)
            url = re.search(r"https?://\S+", text)
            return {k: v for k, v in (("commit", sha and sha.group(0)), ("remote", url and url.group(0))) if v}
        folder = folder.parent
    return {}


def default_out(name: str) -> Path:
    """skill-or-skip-runs/<skill>/<date-time>, always a folder that doesn't exist yet. The skill's name comes from its
    frontmatter, so it's untrusted: an absolute path or "../" in it would otherwise pick where results are written."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip(".-")[:60] or "skill"
    stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    out, n = Path("skill-or-skip-runs", slug, stamp), 2
    while out.exists():
        out, n = Path("skill-or-skip-runs", slug, f"{stamp}-{n}"), n + 1
    return out


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skill", type=Path, required=True)
    ap.add_argument("--tests", type=Path, required=True)
    ap.add_argument("--models", nargs="+", help="overrides the tests file's model list")
    ap.add_argument("--repeats", type=int, default=1, help="runs per case, model and mode (outputs vary run to run)")
    ap.add_argument("--no-forced", action="store_true",
                    help="skip the forced arm (claude-code models told to use the skill by name)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--i-read-it", action="store_true", help="run even though the safety scan came back red")
    args = ap.parse_args()

    tests = json.loads(args.tests.read_text(encoding="utf-8"))
    cases, models = tests["cases"], args.models or tests.get("models", [])
    register_commands(tests.get("commands", {}))
    if not cases or not models:
        raise SystemExit("need at least one case and one model")
    for ref in models:
        split_ref(ref)
    if problems := missing_setup(models):
        raise SystemExit("Fix before running:\n  " + "\n  ".join(problems))

    safety = scan(args.skill)
    if safety["verdict"] == "red" and not args.i_read_it:
        raise SystemExit("Safety scan is RED. Run scan.py, read the flagged lines, then re-run with --i-read-it if they're fine.")

    name = safety["skill"]
    out = args.out or default_out(name)
    if (out / "results.json").exists():
        raise SystemExit(f"{out / 'results.json'} already exists: use another --out so the earlier run isn't overwritten.")
    out.mkdir(parents=True, exist_ok=True)
    text = skill_body(args.skill)

    def modes_for(ref: str) -> tuple[str, ...]:
        return ("without", "with") if args.no_forced or not ref.startswith("claude-code:") else ("without", "with", "forced")

    jobs = [(c, m, mode, r) for c in cases for m in models for mode in modes_for(m) for r in range(args.repeats)]
    print(f"{len(jobs)} runs: {len(cases)} cases x {len(models)} models x their modes x {args.repeats}", file=sys.stderr)

    def run(job: tuple) -> dict:
        case, ref, mode, rep = job
        prompt = case["prompt"]
        if mode == "forced":
            prompt = f"Use the {name} skill.\n\n{prompt}"
        row = {"case": case["id"], "model": ref, "mode": mode, "repeat": rep}
        loaded = mode in ("with", "forced")
        try:
            reply = ask(ref, prompt, skill_text=text if loaded else None, skill_dir=args.skill if loaded else None)
            row |= {"output": reply.text, "seconds": round(reply.seconds, 1), "tokens_in": reply.tokens_in,
                    "tokens_out": reply.tokens_out, "cost_usd": reply.cost_usd, "triggered": reply.triggered,
                    "model_used": reply.model_used, "tools_used": reply.tools_used}
            status = f"  ok   {ref:<34} {mode:<7} {case['id']}"
        except (ProviderError, OSError, subprocess.TimeoutExpired) as e:
            row["error"] = str(e)
            status = f"  FAIL {ref:<34} {mode:<7} {case['id']}: {e}"
        with _print_lock:
            print(status, file=sys.stderr)
        return row

    with ThreadPoolExecutor(WORKERS) as pool:
        runs = list(pool.map(run, jobs))

    results = {
        "skill": name, "description": safety["description"], "source": source_of(args.skill),
        "ran_at": dt.datetime.now().isoformat(timespec="minutes"), "models": models, "repeats": args.repeats,
        "forced_arm": not args.no_forced, "dry_run": all(m.startswith("dry-run:") for m in models),
        "tests": tests, "safety": safety, "runs": runs,
    }
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    failed = sum("error" in r for r in runs)
    if failed == len(runs):
        print(f"\nNo model answered, so there's nothing to grade. Fix the error above (often a sign-in), then run this again "
              f"with a new --out folder. The errors are saved in {out / 'results.json'}.", file=sys.stderr)
        return 1
    print(f"\nWrote {out / 'results.json'} ({failed} failed). Next, grade: {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
