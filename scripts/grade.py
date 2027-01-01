#!/usr/bin/env python3
# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""Score a run: fixed checks on every output, then an optional blind judge per pair.

Usage: grade.py <run-dir> [--judge provider:model | --no-judge]

Fixed checks come from each case's "checks" list in the tests file:
  {"type": "max_grade", "value": 8}           Flesch-Kincaid grade level at most 8
  {"type": "max_words", "value": 120}
  {"type": "min_words", "value": 40}
  {"type": "avoid", "value": ["delve", "—"]}   none of these phrases
  {"type": "include", "value": ["Belpoint"]}   all of these phrases
  {"type": "regex_absent", "value": "^#+ "}    pattern must not match

The judge sees the task, the rubric and two answers labelled A and B in random order,
never which one had the skill. Use a judge from a different company than the models
under test where you can: models tend to prefer their own family's writing.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from providers import ProviderError, ask, missing_setup, register_commands  # noqa: E402

JUDGE_PROMPT = """You are judging two answers to the same task. Judge only against the rubric.

TASK
{task}

RUBRIC
{rubric}

ANSWER A
{a}

ANSWER B
{b}

Reply with JSON only: {{"winner": "A" | "B" | "tie", "reason": "<one sentence>"}}"""

DEFAULT_RUBRIC = "Which answer does the task better? Prefer specific, accurate, natural writing over generic or padded writing."


def syllables(word: str) -> int:
    word = word.lower().strip(".,!?;:'\"()")
    if not word:
        return 0
    groups = re.findall(r"[aeiouy]+", word)
    count = len(groups) - (1 if word.endswith("e") and not word.endswith(("le", "ee")) and len(groups) > 1 else 0)
    return max(count, 1)


def grade_level(text: str) -> float:
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", text)
    sentences = max(len(re.findall(r"[.!?]+(\s|$)", text)), 1)
    if not words:
        return 0.0
    return round(0.39 * len(words) / sentences + 11.8 * sum(map(syllables, words)) / len(words) - 15.59, 1)


def run_check(check: dict, text: str) -> dict:
    kind, value = check["type"], check.get("value")
    words = len(text.split())
    if kind == "max_grade":
        g = grade_level(text)
        return {"passed": g <= value, "detail": f"grade {g}"}
    if kind == "max_words":
        return {"passed": words <= value, "detail": f"{words} words"}
    if kind == "min_words":
        return {"passed": words >= value, "detail": f"{words} words"}
    if kind == "avoid":
        hits = [p for p in value if p.lower() in text.lower()]
        return {"passed": not hits, "detail": ", ".join(hits) or "none"}
    if kind == "include":
        missing = [p for p in value if p.lower() not in text.lower()]
        return {"passed": not missing, "detail": "missing " + ", ".join(missing) if missing else "all present"}
    if kind == "regex_absent":
        n = len(re.findall(value, text, re.M))
        return {"passed": n == 0, "detail": f"{n} match(es)"}
    raise SystemExit(f"unknown check type {kind!r}")


# Agent CLIs sometimes reply about the task instead of doing it: an empty reply, "no task was provided",
# or a plan waiting for approval. Those say the route is broken, not that the skill helped or hurt.
NON_ANSWER = re.compile(
    r"\b(no|not any) (task|draft|input|content|text|source text)\b[^.]{0,60}\b(provided|included|present|given)\b"
    r"|\bplease (provide|include|share) the (task|text|draft|input|content|source|details|document|prompt)\b"
    r"|\bimplementation_plan\b"  # the plan file some agent CLIs write and wait on
    r"|\bimplementation plan\b[^.]{0,80}\b(review|approve|approval|proceed)\b",
    re.IGNORECASE,
)


def not_an_answer(text: str) -> bool:
    # Only an empty reply is a non-answer on its own: "42" or "Subscribe now" can be the right answer to the task.
    return not text.strip() or bool(NON_ANSWER.search(text))


def parse_verdict(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        data = {}
    winner = str(data.get("winner", "")).strip().upper()
    if winner not in {"A", "B", "TIE"}:
        raise ProviderError(f"judge reply wasn't the JSON asked for: {text[:200]}")
    return {"winner": winner, "reason": data.get("reason", "")}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path)
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--judge", help="provider:model; overrides the tests file's judge")
    group.add_argument("--no-judge", action="store_true")
    args = ap.parse_args()

    path = args.run_dir / "results.json"
    results = json.loads(path.read_text(encoding="utf-8"))
    tests = results["tests"]
    cases = {c["id"]: c for c in tests["cases"]}

    for row in results["runs"]:
        if "output" in row:
            row["checks"] = [{**c, **run_check(c, row["output"])} for c in cases[row["case"]].get("checks", [])]
            row["no_answer"] = not_an_answer(row["output"])

    # A finished run isn't always a run that worked. Stop here instead of building a report with nothing in it.
    if not any("output" in row and not row["no_answer"] for row in results["runs"]):
        errors = list(dict.fromkeys(row["error"] for row in results["runs"] if "error" in row))
        raise SystemExit("There are no real answers in this run, so there's nothing to grade. Fix the problem and run it again with a new --out folder."
                         + "".join(f"\n  {e}" for e in errors[:3]))

    register_commands(tests.get("commands", {}))
    judge = None if args.no_judge else (args.judge or tests.get("judge"))
    # SKILL.md says to grade once per judge family. Keep the previous judge's verdicts so report.py can show where
    # the judges disagree; grading again with the same judge just replaces its own.
    earlier = [e for e in results.get("earlier_judges", []) if e["judge"] != judge]
    if results.get("judge") and results["judge"] != judge and results.get("judgments"):
        earlier.append({"judge": results["judge"], "judgments": results["judgments"]})
    results["earlier_judges"] = earlier
    results["judge"] = judge
    results["judgments"] = []
    if judge:
        if problems := missing_setup([judge]):
            raise SystemExit("Fix before judging:\n  " + "\n  ".join(problems))
        # Pairs with a non-answer on either side aren't judged: the judge would score an empty reply, not the skill.
        by_key = {(r["case"], r["model"], r["repeat"], r["mode"]): r for r in results["runs"]
                  if "output" in r and not r["no_answer"]}
        # One pair per skill arm: "with" (installed, Claude decides) and "forced" (named in the prompt),
        # each against the same model's answer without the skill.
        pairs = sorted({(*k[:3], arm) for k in by_key for arm in ("with", "forced")
                        if (*k[:3], arm) in by_key and (*k[:3], "without") in by_key})
        rubric = tests.get("rubric", DEFAULT_RUBRIC)

        def judge_pair(key: tuple) -> dict:
            case, model, rep, arm = key
            with_first = random.Random(f"{case}|{model}|{rep}|{arm}").random() < 0.5
            skill_run, plain = by_key[(case, model, rep, arm)], by_key[(case, model, rep, "without")]
            a, b = (skill_run, plain) if with_first else (plain, skill_run)
            # "winner": "with" means the answer that had the skill won, whichever arm it came from.
            entry = {"case": case, "model": model, "repeat": rep, "arm": arm, "with_was": "A" if with_first else "B"}
            try:
                reply = ask(judge, JUDGE_PROMPT.format(task=cases[case]["prompt"], rubric=rubric, a=a["output"], b=b["output"]))
                verdict = parse_verdict(reply.text)
                entry["reason"] = verdict["reason"]
                entry["winner"] = "tie" if verdict["winner"] == "TIE" else ("with" if verdict["winner"] == entry["with_was"] else "without")
            except (ProviderError, OSError) as e:  # as run.py: one failed judge call must not lose the rest of the grading
                entry["error"] = str(e)
            return entry

        with ThreadPoolExecutor(4) as pool:
            results["judgments"] = list(pool.map(judge_pair, pairs))
        errors = [j["error"] for j in results["judgments"] if "error" in j]
        print(f"Judged {len(pairs) - len(errors)} of {len(pairs)} pairs with {judge}"
              + (f". The rest failed: {errors[0]}" if errors else ""), file=sys.stderr)

    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Graded {path}. Next, report: {args.run_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
