# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""One call shape for every model: ask(model_ref, system, prompt) -> Reply.

model_ref is "provider:model", e.g. "claude-code:sonnet", "codex:<model>" (ChatGPT plan), "gemini-cli:<model>" (Google account),
"copilot:<model>" (GitHub Copilot plan: Claude, GPT and Gemini models under one sign-in),
"opencode:<provider>/<model>" (any provider signed in to OpenCode, e.g. xai for SuperGrok),
For codex, gemini-cli and copilot, "default" uses whatever model that CLI is set to.
"cmd:<name>:<model>" (any other CLI, from a command template in the tests file),
"anthropic:claude-opus-5-5", "openai:<model>", "google:gemini-3-pro", "openrouter:openai/gpt-6.3-sol",
"dry-run:anything". Model names change every few months, so none are hard-coded;
the provider passes whatever follows the colon straight through.

API providers put the skill in the system prompt: that measures "does it help once
loaded" on any vendor. claude-code installs the skill in a throwaway project and
lets Claude decide whether to load it: that also measures "does it trigger". codex runs
ChatGPT's models through the Codex CLI on a ChatGPT plan, with the skill as the project's
AGENTS.md (always loaded, so it measures "does it help", not triggering). The other plan CLIs
work the same way: the skill goes in the instructions file that CLI reads from the project
folder (GEMINI.md, AGENTS.md), or into the prompt itself for cmd: templates.
Standard library only, so the scripts run anywhere Python 3.10+ does.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from scan import folder_name  # the scripts run from this folder, so scan.py sits beside this file

KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "google": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}
TIMEOUT = 300


def _model_flag(flag: str, model: str) -> list[str]:
    return [] if model == "default" else [flag, model]
PLAN_CLIS = {"claude-code": "claude", "codex": "codex", "gemini-cli": "gemini", "copilot": "copilot", "opencode": "opencode"}
LOGIN_HINT = {
    "claude": "install Claude Code and sign in",
    "codex": "npm i -g @openai/codex, then codex login",
    "gemini": "npm i -g @google/gemini-cli, then run gemini once and sign in with Google",
    "copilot": "npm i -g @github/copilot, then copilot login",
    "opencode": "npm i -g opencode-ai, then opencode auth login (pick the provider, e.g. xAI for SuperGrok)",
}
COMMANDS: dict[str, str] = {}  # cmd: templates from the tests file, e.g. {"grok": "grok-build -p {prompt} -m {model}"}


def register_commands(templates: dict[str, str]) -> None:
    COMMANDS.update(templates)


@dataclass
class Reply:
    text: str
    seconds: float
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    triggered: bool | None = None  # claude-code only: did the agent load the skill?
    model_used: str | None = None  # what the CLI reports it ran, when the ref said "default"
    tools_used: list[str] | None = None  # claude-code only: every tool the agent called, in order


class ProviderError(RuntimeError):
    pass


def split_ref(ref: str) -> tuple[str, str]:
    provider, sep, model = ref.partition(":")
    if not sep or not model:
        raise ProviderError(f"model must look like provider:model, got {ref!r}")
    if provider not in {*KEY_ENV, *PLAN_CLIS, "cmd", "dry-run"}:
        raise ProviderError(f"unknown provider {provider!r}")
    return provider, model


def missing_setup(refs: list[str]) -> list[str]:
    """Problems to fix before spending anything, one line each."""
    problems = []
    for ref in refs:
        provider, model = split_ref(ref)
        env = KEY_ENV.get(provider)
        if env and not os.environ.get(env):
            problems.append(f"{ref}: set {env}")
        binary = PLAN_CLIS.get(provider)
        if binary and not shutil.which(binary):
            problems.append(f"{ref}: the {binary} CLI isn't on PATH ({LOGIN_HINT[binary]})")
        if provider == "cmd":
            name = model.partition(":")[0]
            if name not in COMMANDS:
                problems.append(f"{ref}: add \"{name}\" to \"commands\" in the tests file")
            elif not shutil.which(shlex.split(COMMANDS[name])[0]):
                problems.append(f"{ref}: {shlex.split(COMMANDS[name])[0]} isn't on PATH")
    return sorted(set(problems))


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json", **headers})
    host = url.split("/")[2]
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        raise ProviderError(f"HTTP {e.code} from {host}: {detail}") from None
    except urllib.error.URLError as e:
        raise ProviderError(f"can't reach {host}: {e.reason}") from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        # A read timeout, a dropped connection or a body that isn't JSON happens after urlopen returns, so
        # it isn't a URLError. Without this it would abort a whole grading run and lose every judgment so far.
        raise ProviderError(f"{host}: {type(e).__name__}: {e}") from None


def _anthropic(model: str, system: str | None, prompt: str) -> Reply:
    body = {"model": model, "max_tokens": 4096, "messages": [{"role": "user", "content": prompt}]}
    if system:
        body["system"] = system
    t = time.monotonic()
    data = _post("https://api.anthropic.com/v1/messages", body,
                 {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    u = data.get("usage", {})
    return Reply(text, time.monotonic() - t, u.get("input_tokens"), u.get("output_tokens"))


def _chat_completions(url: str, key: str, model: str, system: str | None, prompt: str, extra: dict) -> Reply:
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    t = time.monotonic()
    data = _post(url, {"model": model, "messages": messages, **extra}, {"authorization": f"Bearer {key}"})
    choices = data.get("choices") or []
    if not choices:
        raise ProviderError(f"no choices in reply: {json.dumps(data)[:300]}")
    u = data.get("usage", {})
    return Reply(choices[0]["message"].get("content") or "", time.monotonic() - t,
                 u.get("prompt_tokens"), u.get("completion_tokens"), u.get("cost"))


def _google(model: str, system: str | None, prompt: str) -> Reply:
    body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    t = time.monotonic()
    data = _post(url, body, {"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    u = data.get("usageMetadata", {})
    return Reply("".join(p.get("text", "") for p in parts), time.monotonic() - t,
                 u.get("promptTokenCount"), u.get("candidatesTokenCount"))


def _claude_code(model: str, skill_dir: Path | None, prompt: str) -> Reply:
    """Runs the real Claude Code agent in an empty project, with or without the skill installed.

    --setting-sources project keeps the user's own CLAUDE.md, skills and plugins out of the run,
    so "without" really is without. Tools that change things are switched off: a writing skill
    needs none, and an unvetted skill shouldn't get a shell.
    """
    with tempfile.TemporaryDirectory(prefix="skill-or-skip-") as tmp:
        if skill_dir:
            # folder_name, not skill_dir.name: from inside the skill folder `--skill .` has an empty name, which would copy
            # SKILL.md straight into .claude/skills/ where Claude doesn't look for it.
            shutil.copytree(skill_dir, Path(tmp, ".claude", "skills", folder_name(skill_dir)))
        cmd = ["claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose",
               "--setting-sources", "project",
               "--disallowedTools", "Bash", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch", "Task"]
        proc, seconds = _run_cli(cmd, tmp, prompt)

    triggered, result, used_model, tools = False, None, None, []
    for line in proc.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "system" and event.get("model"):
            used_model = event["model"]
        elif event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") != "tool_use":
                    continue
                tools.append(block.get("name", "?"))
                if block.get("name") == "Skill" or "SKILL.md" in json.dumps(block.get("input", {})):
                    triggered = True
        elif event.get("type") == "result":
            result = event
    if not result or result.get("is_error"):
        reason = (result or {}).get("result") or proc.stderr.strip()[:300] or "no result event"
        raise ProviderError(f"claude-code:{model}: {reason}")
    u = result.get("usage", {})
    # Claude reports cached input separately; count all of it, as Codex's input_tokens does,
    # so the two are comparable. Most of it is Claude Code's own instructions, read from cache.
    tokens_in = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return Reply(result.get("result", ""), seconds, tokens_in, u.get("output_tokens"),
                 result.get("total_cost_usd"), triggered if skill_dir else None, used_model, tools)


CODEX_DOC_LIMIT = 32 * 1024  # what Codex reads of AGENTS.md unless told otherwise


def _codex_doc_limit(skill_text: str | None) -> list[str]:
    """Codex drops everything past 32 KiB of AGENTS.md without saying so, so a big skill would be tested with its tail
    missing while the report says it was always loaded. For a skill over the limit, raise the limit for this run.
    Checked with `codex debug prompt-input` (codex-cli 0.177.4): the last line of a 50 KB AGENTS.md was missing by
    default and present with this flag. Smaller skills get no flag, so they run exactly as before."""
    size = len(skill_text.encode("utf-8")) if skill_text else 0
    return ["-c", f"project_doc_max_bytes={size + 4096}"] if size > CODEX_DOC_LIMIT else []


def _codex(model: str, skill_text: str | None, prompt: str) -> Reply:
    """ChatGPT models via `codex exec` on the user's ChatGPT login. Read-only sandbox: the agent can't
    change files or run anything that writes. The user's global ~/.codex/AGENTS.md still loads in both
    modes, so keep it short or the comparison measures it too."""
    with tempfile.TemporaryDirectory(prefix="skill-or-skip-") as tmp:
        if skill_text:
            Path(tmp, "AGENTS.md").write_text(skill_text, encoding="utf-8")
        last = Path(tmp, ".last-message.txt")
        cmd = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", *_codex_doc_limit(skill_text), *_model_flag("-m", model),
               "--json", "--output-last-message", str(last), "-"]
        proc, seconds = _run_cli(cmd, tmp, prompt)
        text = last.read_text(encoding="utf-8", errors="replace") if last.exists() else ""
    if proc.returncode != 0 or not text.strip():
        raise ProviderError(f"codex:{model}: {(proc.stderr or proc.stdout).strip()[-300:] or 'no reply'}")
    usage, model_seen = _codex_events(proc.stdout)
    # Without --json, codex exec prints a header with "model: <id>"; keep that as a fallback.
    header = re.search(r"^model:\s*(\S+)", proc.stderr + proc.stdout, re.M)
    return Reply(text, seconds, usage.get("input_tokens"), usage.get("output_tokens"),
                 model_used=model_seen or (header.group(1) if header else None))


def _codex_events(stdout: str) -> tuple[dict, str | None]:
    """Token totals and model from codex exec --json. The event schema isn't documented as stable,
    so this looks for any "usage" object and "model" string rather than one exact event shape,
    and adds usage up across turns."""
    totals: dict[str, int] = {}
    model = None

    def walk(node: object) -> None:
        nonlocal model
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "usage" and isinstance(value, dict):
                    for k, v in value.items():
                        if isinstance(v, int):
                            totals[k] = totals.get(k, 0) + v
                elif key == "model" and isinstance(value, str) and not model:
                    model = value
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for line in stdout.splitlines():
        try:
            walk(json.loads(line))
        except json.JSONDecodeError:
            continue
    return totals, model


def _run_cli(cmd: list[str], cwd: str, stdin: str | None = None) -> tuple[subprocess.CompletedProcess, float]:
    """The prompt goes on stdin, not the command line: Windows runs npm CLIs through .cmd shims,
    which mangle quotes and newlines in arguments. shutil.which finds those shims by full path,
    which subprocess can't do on its own on Windows. Output is decoded as UTF-8 whatever the console uses."""
    exe = shutil.which(cmd[0])
    if not exe:
        raise ProviderError(f"{cmd[0]} isn't on PATH")
    t = time.monotonic()
    proc = subprocess.run([exe, *cmd[1:]], cwd=cwd, input=stdin, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)
    return proc, time.monotonic() - t


def _checked(proc: subprocess.CompletedProcess, name: str) -> str:
    if proc.returncode != 0:
        raise ProviderError(f"{name} exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}")
    return proc.stdout


def _in_project(instructions_file: str, skill_text: str | None, cmd: list[str], stdin: str | None,
                extra_files: dict[str, str] | None = None) -> tuple[str, float]:
    """Run a CLI in a throwaway folder whose instructions file holds the skill (with) or doesn't exist (without).
    extra_files (name -> text) are written there in both modes, so the two modes differ only by the skill."""
    with tempfile.TemporaryDirectory(prefix="skill-or-skip-") as tmp:
        if skill_text:
            Path(tmp, instructions_file).write_text(skill_text, encoding="utf-8")
        for name, text in (extra_files or {}).items():
            Path(tmp, name).write_text(text, encoding="utf-8")
        proc, seconds = _run_cli(cmd, tmp, stdin)
        return _checked(proc, cmd[0]), seconds


# Gemini CLI needs a -p value; the real prompt arrives on stdin. Same words in both modes.
STDIN_NUDGE = "Do the task in the input above."


def _gemini_cli(model: str, skill_text: str | None, prompt: str) -> Reply:
    # --approval-mode plan is Gemini CLI's read-only mode: no edits, no shell.
    out, seconds = _in_project("GEMINI.md", skill_text,
                               ["gemini", "-p", STDIN_NUDGE, *_model_flag("-m", model), "-o", "json", "--approval-mode", "plan"], prompt)
    try:
        data = json.loads(out[out.index("{"):])
    except ValueError:
        return Reply(out.strip(), seconds)
    models = (data.get("stats") or {}).get("models") or {}
    tokens = next(iter(models.values()), {}).get("tokens", {}) if models else {}
    return Reply(data.get("response", ""), seconds, tokens.get("prompt"), tokens.get("candidates"))


# Copilot ignores stdin, and its npm shim mangles a long prompt passed as an argument on Windows,
# so the task goes in a file and the -p argument stays one short line. Same words in both modes.
TASK_FILE_NUDGE = "Read TASK.md in this folder and do the task in it. Reply with only the result: no notes about files or steps."


def _copilot(model: str, skill_text: str | None, prompt: str) -> Reply:
    # One GitHub Copilot plan reaches Claude, GPT and Gemini models. Shell and file writes are denied.
    with tempfile.TemporaryDirectory(prefix="skill-or-skip-") as tmp:
        if skill_text:
            Path(tmp, "AGENTS.md").write_text(skill_text, encoding="utf-8")
        Path(tmp, "TASK.md").write_text(prompt, encoding="utf-8")
        cmd = ["copilot", "-p", TASK_FILE_NUDGE, "-s", *_model_flag("--model", model), "--no-ask-user",
               "--deny-tool=shell", "--deny-tool=write"]
        proc, seconds = _run_cli(cmd, tmp)
        return Reply(_checked(proc, cmd[0]).strip(), seconds)


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


# OpenCode allows every tool unless told otherwise: its default policy starts with "*": allow, so shell,
# edits and web access would run unasked. The throwaway folder gets this opencode.json, which denies
# everything except reading it; "*" also covers any tool OpenCode adds later. This is the V1 syntax that
# `npm i -g opencode-ai` installs (checked against 1.19.6, which rejects V2's "permissions" array).
OPENCODE_CONFIG = json.dumps({
    "$schema": "https://opencode.ai/config.json",
    "permission": {"*": "deny", "read": "allow", "glob": "allow", "grep": "allow", "list": "allow"},
}, indent=2)


def _opencode(model: str, skill_text: str | None, prompt: str) -> Reply:
    """OpenCode signs in to many providers' plans (xAI SuperGrok, GitHub Copilot and others); model is provider/model.
    Shell, edits, web and anything outside the throwaway folder are denied by OPENCODE_CONFIG, not left to approval prompts."""
    # opencode run takes the message as an argument only; on Windows keep prompts to one line for this route.
    out, seconds = _in_project("AGENTS.md", skill_text, ["opencode", "run", "-m", model, "--format", "json", prompt], None,
                               extra_files={"opencode.json": OPENCODE_CONFIG})
    texts = []
    for line in out.splitlines():
        try:
            part = json.loads(line).get("part", {})
        except (json.JSONDecodeError, AttributeError):
            continue
        if part.get("type") == "text" and part.get("text"):
            texts.append(part["text"])
    return Reply("\n".join(texts) if texts else ANSI.sub("", out).strip(), seconds)


def _cmd(spec: str, skill_text: str | None, prompt: str) -> Reply:
    """Any other CLI (Grok Build, Qwen Code, Kimi...) from a template. Arguments are filled in one by one
    and run without a shell, so a prompt can't inject commands. The skill rides in the prompt."""
    name, _, model = spec.partition(":")
    if skill_text:
        prompt = f"Follow these instructions while doing the task.\n\n<instructions>\n{skill_text}\n</instructions>\n\nTask:\n{prompt}"
    cmd = [arg.replace("{model}", model).replace("{prompt}", prompt) for arg in shlex.split(COMMANDS[name])]
    with tempfile.TemporaryDirectory(prefix="skill-or-skip-") as tmp:
        proc, seconds = _run_cli(cmd, tmp)
    return Reply(ANSI.sub("", _checked(proc, cmd[0])).strip(), seconds)


def _dry_run(model: str, system: str | None, prompt: str) -> Reply:
    """Exercises the whole pipeline for free. Judge prompts get a made-up verdict so the report fills in."""
    if "Reply with JSON only" in prompt:
        winner = "ABT"[sum(map(ord, prompt)) % 3].replace("T", "tie")
        return Reply(json.dumps({"winner": winner, "reason": "dry run: no model called"}), 0.01)
    mode = "WITH the skill" if system else "WITHOUT the skill"
    text = (f"[dry run, no model called] {model} answering {mode}.\n\n"
            f"Prompt was: {prompt[:120]}")
    return Reply(text, 0.01, len(prompt.split()), len(text.split()), 0.0)


def ask(ref: str, prompt: str, skill_text: str | None = None, skill_dir: Path | None = None) -> Reply:
    """skill_text goes in the system prompt for API providers; claude-code installs skill_dir instead."""
    try:
        return _ask(ref, prompt, skill_text, skill_dir)
    except subprocess.TimeoutExpired as e:
        # A CLI that's waiting on a sign-in or a permission prompt never exits on its own.
        raise ProviderError(f"{e.cmd[0]} didn't finish within {TIMEOUT}s (waiting on a login or permission prompt?)") from None


def _ask(ref: str, prompt: str, skill_text: str | None, skill_dir: Path | None) -> Reply:
    provider, model = split_ref(ref)
    if provider == "claude-code":
        return _claude_code(model, skill_dir, prompt)
    if provider == "codex":
        return _codex(model, skill_text, prompt)
    if provider == "gemini-cli":
        return _gemini_cli(model, skill_text, prompt)
    if provider == "copilot":
        return _copilot(model, skill_text, prompt)
    if provider == "opencode":
        return _opencode(model, skill_text, prompt)
    if provider == "cmd":
        return _cmd(model, skill_text, prompt)
    if provider == "anthropic":
        return _anthropic(model, skill_text, prompt)
    if provider == "openai":
        return _chat_completions("https://api.openai.com/v1/chat/completions", os.environ["OPENAI_API_KEY"],
                                 model, skill_text, prompt, {})
    if provider == "openrouter":
        return _chat_completions("https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"],
                                 model, skill_text, prompt, {"usage": {"include": True}})
    if provider == "google":
        return _google(model, skill_text, prompt)
    return _dry_run(model, skill_text, prompt)
