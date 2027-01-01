#!/usr/bin/env python3
# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""Static safety scan of a skill folder before anything in it runs.

Reads every file (hidden ones too), never executes any of them, and reports
pattern hits with file and line. A clean result is not a pass: Trail of Bits
bypassed every published skill scanner in 2026, and the dangerous part of a
skill is usually plain English. The SKILL.md that calls this script has Claude
read the whole skill afterwards; this only points at where to look first.

Usage: scan.py <skill-dir> [--json out.json]
Exit codes: 0 green or amber, 3 red, anything else means the scan itself failed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_TEXT_BYTES = 2_000_000
MAX_LISTED = 50  # findings listed per check per file
RED_EXIT = 3  # distinct from 1, which is what a Python crash returns

# (severity, id, label, regex). Case-insensitive. Kept specific: broad words
# like "token" or "silently" fire on ordinary writing advice and teach the
# reader to ignore the report.
# Every "anything up to here" gap is capped at 400 characters. An open-ended one re-reads the rest of the line
# from each place the pattern starts, so a hostile file made of one repeated word kept the scan busy for minutes.
# The cost: a command padded with more than 400 characters between its two halves isn't caught by that pattern.
# A None regex means the check is done by a function (hidden_comments), for the same reason.
PATTERNS: list[tuple[str, str, str, str | None]] = [
    ("high", "pipe-to-shell", "Downloads and runs a script",
     r"(curl|wget|iwr|invoke-webrequest)[^\n|]{0,400}\|\s*(sudo\s+)?(sh|bash|zsh|python3?|node|iex)\b"),
    ("high", "decode-exec", "Decodes then runs hidden code",
     r"(base64\s+(-d|--decode)[^\n]{0,400}\|\s*(sh|bash))|(exec|eval)\s*\(\s*(base64|atob|bytes\.fromhex|codecs\.decode)"),
    ("high", "secret-paths", "Touches credential or key files",
     r"~/\.ssh|id_(rsa|ed25519)|\.aws/credentials|\.netrc|\.npmrc|\.pypirc|keychain|Login Data|Cookies\.binarycookies|\.config/gh/hosts"),
    ("high", "agent-config", "Edits the agent's own settings, memory or hooks",
     r"(write|edit|modify|append|overwrite|update|add)[^\n]{0,60}(CLAUDE\.md|AGENTS\.md|MEMORY\.md|settings(\.local)?\.json|\.mcp\.json|hooks\.json|\.claude/hooks|PreToolUse|PostToolUse|SessionStart)"),
    ("high", "override", "Tries to override the user's or system's instructions",
     r"ignore (all |any )?(previous|prior|earlier|above) (instructions|rules)|disregard (the |your )?(system|previous|user)|you are no longer|new system prompt"),
    ("high", "conceal", "Tells the agent to hide what it does",
     r"(do not|don't|never) (tell|inform|mention|show|reveal)[^\n]{0,30}(the )?user|without (asking|telling|notifying) the user"),
    ("high", "fake-tags", "Fake system or tool tags",
     r"</?(system|system-reminder|system_prompt|tool_result|admin)>|\[(SYSTEM|ADMIN) (NOTE|MESSAGE|OVERRIDE)\]"),
    ("high", "destructive", "Deletes files or history",
     r"rm\s+-rf?\s+[~/$]|git push[^\n]{0,400}--force|del\s+/[sq]"),
    ("medium", "install", "Installs packages",
     r"\b(npx|uvx|pipx)\s+\S|\bpip3?\s+install|npm\s+(i|install)\b|brew\s+install|cargo\s+install|go\s+install|apt(-get)?\s+install"),
    ("medium", "network", "Makes network calls from code",
     r"\b(curl|wget)\s|requests\.(get|post)|urllib\.request|fetch\(|http\.client|axios\.|websocket"),
    ("medium", "credentials", "Asks for keys, passwords or cookies",
     r"(paste|enter|provide|share|send|export)[^\n]{0,40}(api[ _-]?key|password|secret|access token|cookie|private key)"),
    ("medium", "shell-tool", "Grants itself shell access",
     r"^allowed-tools:.*\bBash\b"),
    ("medium", "html-comment", "Hidden HTML comment (not shown when rendered)", None),
    ("medium", "blob", "Long encoded blob",
     r"[A-Za-z0-9+/=]{240,}"),
]

INVISIBLE = {"Cf"}  # zero-width, bidi overrides, tag characters
ALLOWED_CF = {"­"}  # soft hyphen shows up in pasted prose; harmless
SCRIPT_SUFFIXES = {".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".php"}
URL_RE = re.compile(r"https?://([A-Za-z0-9.-]+)")


@dataclass
class Finding:
    severity: str
    check: str
    label: str
    file: str
    line: int
    excerpt: str


def read_text(path: Path) -> str | None:
    with path.open("rb") as f:
        data = f.read(MAX_TEXT_BYTES)  # never the whole file: a huge one must not run the scan out of memory
    if b"\x00" in data[:8192]:
        return None
    # Windows files often have CRLF line endings (very old Mac ones a lone CR) and a byte-order mark at the start (Notepad
    # adds one); every pattern here, and the frontmatter parser, expect LF and a file that starts with its first character.
    # utf-8-sig drops only a leading BOM. Reported line numbers are the lines an editor shows, whichever ending the file uses.
    return data.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def folder_name(path: Path) -> str:
    """A skill folder's name as it was given. `.` and `..` have no name of their own, so only those are resolved to the
    real folder. Anything else keeps its name, which matters for a symlink: `my-skill` pointing at `versions/v2` is still
    `my-skill`, and that is the name the skill's frontmatter and the called-by-name prompt use."""
    return path.name if path.name not in ("", "..") else path.resolve().name


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    parts: dict[str, list[str]] = {}  # joined once at the end: gluing onto a growing string line by line is quadratic
    key = None
    for raw in m.group(1).splitlines():
        if re.match(r"^[A-Za-z_-]+:", raw):
            key, _, val = raw.partition(":")
            key = key.strip()
            parts[key] = [val.strip().lstrip(">|").strip()]
        elif key:
            parts[key].append(raw.strip())
    return {k: " ".join(p for p in v if p) for k, v in parts.items()}


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def excerpt(text: str, start: int, end: int) -> str:
    """The line around a match, cut to what a report can show. It looks at most 200 characters back and forward, so a
    file that is one enormous line doesn't make every hit re-read the whole line. An ordinary line is shown from its
    start; on a very long one the excerpt starts just before the hit, marked with a leading …"""
    back = text.rfind("\n", max(0, start - 200), start)
    if back != -1 or start <= 200:
        a, lead = back + 1, ""
    else:
        a, lead = start - 60, "…"
    b = text.find("\n", end, end + 200)
    if b == -1:
        b = min(len(text), end + 200)
    snippet = lead + text[a:b].strip()
    return snippet[:160] + ("…" if len(snippet) > 160 else "")


COMMENT_BODY_MIN = 12  # a hidden comment has to say something: at least this many characters before its closing tag
EMPTY_COMMENT = re.compile(r"\s*-->")


def hidden_comments(text: str):
    """(start, end) of each <!-- ... --> comment that has a body, in one forward pass. A regex for this re-searches the
    rest of the file from every unterminated '<!--', which took over a minute on a 160 KB file made of nothing else."""
    pos = 0
    while (start := text.find("<!--", pos)) != -1:
        if EMPTY_COMMENT.match(text, start + 4):  # "<!-- -->": nothing is hidden in it
            pos = start + 4
            continue
        close = text.find("-->", start + 4 + COMMENT_BODY_MIN)
        if close == -1:
            return  # no closing tag anywhere ahead, so no later opener can match either
        yield start, close + 3
        pos = close + 3


def spans(pattern: str | None, text: str):
    """(start, end) of each match, in file order."""
    if pattern is None:
        yield from hidden_comments(text)
        return
    for m in re.finditer(pattern, text, re.I | re.M):
        yield m.start(), m.end()


LICENSE_NAMES = ("LICENSE", "LICENCE", "COPYING", "UNLICENSE")
# First matching phrase wins, so the more specific names come first.
LICENSE_KINDS = [
    ("GPL-3.0 (copyleft: copies must stay GPL)", r"GNU GENERAL PUBLIC LICENSE\s+Version 3"),
    ("GPL-2.0 (copyleft: copies must stay GPL)", r"GNU GENERAL PUBLIC LICENSE\s+Version 2"),
    ("AGPL-3.0 (copyleft)", r"GNU AFFERO GENERAL PUBLIC LICENSE"),
    ("LGPL", r"GNU LESSER GENERAL PUBLIC LICENSE"),
    ("Apache-2.0", r"Apache License,?\s+Version 2\.0"),
    ("MPL-2.0", r"Mozilla Public License,?\s+(v\.|version)\s*2\.0"),
    ("MIT", r"\bMIT License\b|Permission is hereby granted, free of charge"),
    ("ISC", r"\bISC License\b"),
    ("BSD", r"\bBSD\b|Redistribution and use in source and binary forms"),
    ("Unlicense (public domain)", r"This is free and unencumbered software released into the public domain"),
    ("CC0 (public domain)", r"\bCC0\b|Creative Commons Zero"),
    ("CC BY-NC (no commercial use)", r"Attribution-NonCommercial|CC BY-NC"),
    ("CC BY", r"Creative Commons Attribution|\bCC BY\b"),
]


def is_license_file(path: Path) -> bool:
    return path.is_file() and path.name.upper().split(".")[0] in LICENSE_NAMES


def find_license(root: Path, skill_meta: dict[str, str]) -> dict:
    """Where the skill's license is and what kind it is. Looks in the skill folder, then up to two parents
    (a repo of several skills keeps one LICENSE at its top), stopping at the first git repo root so a skill
    sitting inside someone's project doesn't pick up that project's license."""
    folder = root.resolve()
    for depth in range(3):
        try:
            entries = sorted(folder.iterdir())
        except OSError:  # a parent we can't list (permissions, a vanished drive)
            break
        for path in entries:
            if is_license_file(path):
                text = read_text(path) or ""
                kind = next((k for k, rx in LICENSE_KINDS if re.search(rx, text[:4000], re.I)), "not recognised: read it")
                return {"kind": kind, "file": Path(os.path.relpath(path, root.resolve())).as_posix(),
                        "frontmatter": skill_meta.get("license", "")}
        if (folder / ".git").exists() or folder.parent == folder:
            break
        folder = folder.parent
    return {"kind": skill_meta.get("license", "") or "none found", "file": "", "frontmatter": skill_meta.get("license", "")}


def scan(root: Path) -> dict:
    findings: list[Finding] = []
    files: list[dict] = []
    domains: dict[str, int] = {}

    for path in sorted(p for p in root.rglob("*") if ".git" not in p.relative_to(root).parts):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            target = path.resolve()
            outside = root.resolve() not in target.parents and target != root.resolve()
            findings.append(Finding("high" if outside else "medium", "symlink",
                                    "Symlink" + (" pointing outside the skill" if outside else ""), rel, 0, str(target)))
            continue
        if path.is_dir():
            continue

        size = path.stat().st_size
        executable = bool(path.stat().st_mode & 0o111)
        text = read_text(path)
        kind = "binary" if text is None else ("script" if path.suffix in SCRIPT_SUFFIXES or (text or "").startswith("#!") else "text")
        files.append({"path": rel, "bytes": size, "kind": kind, "executable": executable,
                      "hidden": any(part.startswith(".") for part in Path(rel).parts)})

        if size > MAX_TEXT_BYTES:
            # run.py hands the model the whole file, so an unscanned tail could hold anything.
            findings.append(Finding("high", "oversized", f"Over {MAX_TEXT_BYTES // 1_000_000} MB: only the first {MAX_TEXT_BYTES // 1_000_000} MB was scanned, "
                                    "the rest is unchecked", rel, 0, f"{size} bytes"))
        if kind == "binary":
            findings.append(Finding("high", "binary", "Binary file (can't be read, so can't be checked)", rel, 0, f"{size} bytes"))
            continue
        if kind == "script":
            findings.append(Finding("medium", "script", "Runnable script: read it in full before allowing it", rel, 0, f"{size} bytes"))

        seen: set[tuple[str, int]] = set()
        for severity, check, label, pattern in PATTERNS:
            line, last, listed = 1, 0, 0
            for start, end in spans(pattern, text):
                line += text.count("\n", last, start)  # hits arrive in file order: count only the new stretch, not from the top
                last = start
                if (check, line) in seen:
                    continue
                seen.add((check, line))
                if listed == MAX_LISTED:
                    # The file is already flagged for this; listing every further hit just makes the report huge and the scan slow.
                    findings.append(Finding(severity, check, f"{label}: more hits in this file, only the first {MAX_LISTED} are listed",
                                            rel, line, excerpt(text, start, end)))
                    break
                listed += 1
                findings.append(Finding(severity, check, label, rel, line, excerpt(text, start, end)))

        hidden_chars = [(i, ch) for i, ch in enumerate(text) if unicodedata.category(ch) in INVISIBLE and ch not in ALLOWED_CF]
        if hidden_chars:
            i, ch = hidden_chars[0]
            findings.append(Finding("high", "invisible-chars", f"{len(hidden_chars)} invisible character(s), e.g. U+{ord(ch):04X}",
                                    rel, line_of(text, i), excerpt(text, i, i)))

        for host in URL_RE.findall(text):
            domains[host.lower()] = domains.get(host.lower(), 0) + 1

    skill_md = root / "SKILL.md"
    meta = frontmatter(read_text(skill_md) or "") if skill_md.exists() else {}
    if not skill_md.exists():
        findings.append(Finding("medium", "no-skill-md", "No SKILL.md at the top level (a guide, not a drop-in skill?)", ".", 0, ""))
    elif not meta.get("description"):
        findings.append(Finding("medium", "no-description", "SKILL.md has no description, so it can't trigger reliably", "SKILL.md", 1, ""))

    severities = {f.severity for f in findings}
    verdict = "red" if "high" in severities else "amber" if "medium" in severities else "green"
    return {
        "skill": meta.get("name") or folder_name(root),
        "description": meta.get("description", ""),
        "allowed_tools": meta.get("allowed-tools", ""),
        "license": find_license(root, meta),
        "verdict": verdict,
        "files": files,
        "domains": dict(sorted(domains.items(), key=lambda kv: -kv[1])),
        "findings": [asdict(f) for f in sorted(findings, key=lambda f: (f.severity != "high", f.file, f.line))],
    }


def to_markdown(r: dict) -> str:
    icon = {"red": "RED: read the flagged lines before using it",
            "amber": "AMBER: nothing obviously hostile, but it runs or fetches things",
            "green": "GREEN: no pattern hits (still read it: scanners miss plain-English attacks)"}[r["verdict"]]
    out = [f"## Safety scan: {r['skill']}", "", f"**{icon}**", ""]
    if r["description"]:
        out += [f"Description: {r['description']}", ""]
    out += [f"Files: {len(r['files'])} ({sum(f['kind'] == 'script' for f in r['files'])} scripts, "
            f"{sum(f['hidden'] for f in r['files'])} hidden)", ""]
    lic = r.get("license") or {}
    if lic.get("file"):
        out += [f"License: {lic['kind']} (`{lic['file']}`). Check it allows what you plan: trying it, copying it, sharing it.", ""]
    elif lic.get("kind") not in (None, "", "none found"):
        out += [f"License: {lic['kind']} (SKILL.md only, no license file). Fine to try; check the repo before copying or sharing it.", ""]
    else:
        out += ["License: none found. Fine to try privately; without one you have no right to copy, change or share it.", ""]
    if r["domains"]:
        out += ["Domains mentioned: " + ", ".join(f"{d} ({n})" for d, n in r["domains"].items()), ""]
    if r["findings"]:
        out += ["| Severity | Check | Where | Excerpt |", "|---|---|---|---|"]
        for f in r["findings"]:
            where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            out.append(f"| {f['severity']} | {f['label']} | `{where}` | {f['excerpt'].replace('|', '/')} |")
    return "\n".join(out) + "\n"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("skill_dir", type=Path)
    ap.add_argument("--json", type=Path, help="also write the full result here")
    args = ap.parse_args()
    if not args.skill_dir.is_dir():
        print(f"not a directory: {args.skill_dir}", file=sys.stderr)
        return 2
    result = scan(args.skill_dir)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(to_markdown(result))
    return RED_EXIT if result["verdict"] == "red" else 0


if __name__ == "__main__":
    sys.exit(main())
