#!/usr/bin/env python3
# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
"""Turn a graded run into one self-contained HTML page: verdict, scoreboard, by task, safety, blind test.

Plain HTML and system fonts: it loads nothing from the internet and follows the reader's light or dark setting.

Usage: report.py <run-dir>    -> <run-dir>/report.html

Answers open in blind mode (A and B, order shuffled per pair) so you can pick before
you know which one had the skill. "Reveal" shows the labels, checks and judge verdict.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

MIN_PAIRS = 3  # one or two judged pairs is a coin flip, not a verdict


def _effect(c: dict) -> str | None:
    """helps / hurts / even from judged pairs, or None below MIN_PAIRS."""
    n = c["with"] + c["without"] + c["tie"]
    if n < MIN_PAIRS:
        return None
    return "helps" if c["with"] > c["without"] else "hurts" if c["without"] > c["with"] else "even"


# What the test showed, from two facts: does the model load the skill on its own, and does the skill help once it's
# loaded. None for load = the route always loads it. These describe results, not orders: "did better without it" means
# the answers without the skill won more often. It doesn't mean the model never used the skill.
ADVICE = {
    (None, "helps"): "Did better with it",
    (None, "hurts"): "Did better without it",
    (None, "even"): "No clear difference",
    (True, "helps"): "Did better with it",
    (False, "helps"): "Did better with it, if you call it by name",
    (True, "hurts"): "Did better without it",
    (False, "hurts"): "Did better without it",
    (True, "even"): "No clear difference",
    (False, "even"): "No clear difference",
}


def skill_loaded(results: dict) -> dict:
    """(case, model, repeat, arm) -> did Claude load the skill in that run; only the arms that load it by choice or by name."""
    return {(r["case"], r["model"], r["repeat"], r["mode"]): r.get("triggered")
            for r in results["runs"] if r["mode"] in ("with", "forced")}


def judge_agreement(results: dict) -> list[dict]:
    """Where an earlier judge (grade.py keeps them in earlier_judges) picked a different winner than the current one."""
    now = {(j["case"], j["model"], j["repeat"], j.get("arm", "with")): j["winner"]
           for j in results.get("judgments", []) if "winner" in j}
    out = []
    for earlier in results.get("earlier_judges", []):
        pairs = differ = 0
        for j in earlier["judgments"]:
            key = (j["case"], j["model"], j["repeat"], j.get("arm", "with"))
            if "winner" in j and key in now:
                pairs += 1
                differ += j["winner"] != now[key]
        out.append({"judge": earlier["judge"], "pairs": pairs, "differ": differ})
    return out


def scoreboard(results: dict) -> list[dict]:
    rows = []
    legacy_forced = results.get("force_skill", False)  # older runs forced the "with" arm itself
    # A pair where Claude didn't load the skill, installed or even when named, compares two plain answers: noise, so skipped.
    loaded = skill_loaded(results)
    judged = defaultdict(lambda: {arm: {"with": 0, "without": 0, "tie": 0, "not_loaded": 0} for arm in ("with", "forced")})
    for j in results.get("judgments", []):
        if "winner" not in j:
            continue
        arm = j.get("arm", "forced" if legacy_forced else "with")
        if loaded.get((j["case"], j["model"], j["repeat"], arm)) is False:
            judged[j["model"]][arm]["not_loaded"] += 1
        else:
            judged[j["model"]][arm][j["winner"]] += 1

    for model in results["models"]:
        runs = [r for r in results["runs"] if r["model"] == model]

        def stat(mode: str) -> dict:
            ok = [r for r in runs if r["mode"] == mode and "output" in r]
            checks = [c["passed"] for r in ok for c in r.get("checks", [])]
            costs = [r["cost_usd"] for r in ok if r.get("cost_usd") is not None]
            tok = [r["tokens_in"] + r["tokens_out"] for r in ok if r.get("tokens_in") is not None and r.get("tokens_out") is not None]
            return {
                "ok": len(ok),
                "failed": sum(1 for r in runs if r["mode"] == mode and "error" in r),
                "checks": f"{sum(checks)}/{len(checks)}" if checks else "–",
                "seconds": round(mean(r["seconds"] for r in ok), 1) if ok else None,
                "words": round(mean(len(r["output"].split()) for r in ok)) if ok else None,
                "cost": mean(costs) if costs else None,
                "tokens": round(mean(tok)) if tok else None,
                "triggered": [r["triggered"] for r in ok if r.get("triggered") is not None],
            }

        wo, w, f = stat("without"), stat("with"), stat("forced")
        natural, forced = judged[model]["with"], judged[model]["forced"]
        trig = w["triggered"] if not legacy_forced else []
        load = (sum(trig) / len(trig) >= 0.5) if trig else None
        effect = _effect(forced) if sum(forced[k] for k in ("with", "without", "tie")) else _effect(natural)
        answered = [r for r in runs if "output" in r]
        silent = sum(1 for r in answered if r.get("no_answer"))
        if answered and silent * 2 > len(answered):
            # Most replies were empty or asked for the task: the route is broken, so no verdict on the skill.
            advice = f"Couldn't test: no real answer in {silent} of {len(answered)} runs"
        else:
            advice = ADVICE.get((load, effect), "Not enough runs to say")
        skill = f if f["ok"] else w  # the arm that shows what the skill does once loaded
        used = sorted({r["model_used"] for r in runs if r.get("model_used")})
        rows.append({
            "model": model, "used": ", ".join(used), "without": wo, "with": w, "forced": f, "skill": skill,
            "natural": natural, "forced_judge": forced, "effect": effect or "unclear", "advice": advice,
            "loads": f"{sum(trig)} of {len(trig)}" if trig else "always",
            "name": pretty(model), "tone": tone(advice), "no_answer": silent,
        })
    return rows


GOOD = {"Did better with it", "Did better with it, if you call it by name"}
BAD = {"Did better without it"}
PROVIDERS = {"claude-code": "Claude", "codex": "ChatGPT", "copilot": "Copilot", "gemini-cli": "Gemini",
             "opencode": "OpenCode", "anthropic": "Claude API", "openai": "OpenAI API", "google": "Gemini API",
             "openrouter": "OpenRouter", "dry-run": "Dry run"}


def tone(advice: str) -> str:
    if advice in GOOD:
        return "good"
    if advice in BAD:
        return "bad"
    if advice.startswith(("Couldn't test", "Not enough")):
        return "none"
    return "neutral"


def pretty(ref: str) -> str:
    """claude-code:opus -> Opus, codex:default -> ChatGPT default, cmd:agy:default -> agy default."""
    provider, _, rest = ref.partition(":")
    if provider == "claude-code":
        return rest.capitalize()
    if provider == "cmd":
        name, _, model = rest.partition(":")
        if name == "agy":
            return "Gemini (Antigravity)" if model in ("", "default") else f"Gemini {model}"
        if name == "ollama":
            return f"{model} (local)"
        return f"{name} {model}".strip()
    label = PROVIDERS.get(provider, provider)
    return f"{label} default" if rest in ("", "default") else f"{label} {rest}"


def names(rows: list[dict]) -> str:
    n = [r["name"] for r in rows]
    if len(n) > 3:
        return f"{len(n)} models"
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def headline(rows: list[dict]) -> str:
    good = [r for r in rows if r["tone"] == "good"]
    bad = [r for r in rows if r["tone"] == "bad"]
    tested = [r for r in rows if r["tone"] != "none"]
    if not tested:
        return "Not enough runs to say yet."
    if good:
        return f"{names(good)} did better with it." + (f" {names(bad)} did better without it." if bad else "")
    return "No model did clearly better with it."


def by_task(results: dict) -> list[dict]:
    """Skill won / lost per case across every model, counting the pairs the scoreboard counts."""
    legacy_forced = results.get("force_skill", False)
    loaded = skill_loaded(results)
    out = {c["id"]: {"case": c["id"], "with": 0, "without": 0, "tie": 0} for c in results["tests"]["cases"]}
    for j in results.get("judgments", []):
        if "winner" not in j or j["case"] not in out:
            continue
        arm = j.get("arm", "forced" if legacy_forced else "with")
        if loaded.get((j["case"], j["model"], j["repeat"], arm)) is False:
            continue
        out[j["case"]][j["winner"]] += 1
    return list(out.values())


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<meta name="generator" content="Skill or Skip by Kirk Clarke, https://github.com/kclarkedesign/skill-or-skip">
<style>
/* A plain look: the reader's own system font, one light and one dark set of colors, nothing loaded from the internet.
   Blue means the skill won, orange means the answer without it won. */
:root{color-scheme:light dark;--page:#f6f8fa;--panel:#fff;--soft:#eef1f5;--line:#d5dbe3;--text:#1b2330;--quiet:#566173;--link:#1d5fc4;--with:#1d5fc4;--with-bg:#e8f0fc;--without:#ad4a0b;--without-bg:#fdf0e6;--warn:#7a5600;--warn-bg:#fdf5dc;--ok:#1c6b3a;--ok-bg:#e6f4ea}
@media (prefers-color-scheme:dark){:root{--page:#12171f;--panel:#1a212b;--soft:#222b37;--line:#364152;--text:#e7ebf1;--quiet:#a4afbf;--link:#86b4ff;--with:#86b4ff;--with-bg:#1b2c47;--without:#f5a76c;--without-bg:#3a2617;--warn:#ecc75f;--warn-bg:#352c13;--ok:#82d09a;--ok-bg:#173022}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--text);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:var(--link)}
.wrap{max-width:1100px;margin:0 auto;padding:0 20px 64px;display:flex;flex-direction:column;gap:40px}
nav{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;padding:16px 0;border-bottom:1px solid var(--line)}
.wm{font-weight:700;font-size:18px}.by{font-weight:400;font-size:15px;margin-left:4px}
.links{display:flex;flex-wrap:wrap;align-items:center;gap:8px 20px;font-size:15px}
h1{margin:0;font-size:clamp(28px,4.4vw,42px);line-height:1.15;font-weight:700;text-wrap:balance}
h2{margin:0;font-size:24px;line-height:1.25;font-weight:700}
.ey{font-size:18px;font-weight:700}header .ey{font-size:14px;font-weight:400;color:var(--quiet)}
.lead{margin:0;font-size:18px;max-width:720px}
.note,.meta{margin:0;font-size:13px;color:var(--quiet)}
section{display:flex;flex-direction:column;gap:14px}
.pill{display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:6px;border:1px solid var(--line);background:var(--panel);color:var(--text);font:inherit;font-size:15px;font-weight:600;cursor:pointer;text-decoration:none}
.pill.primary{background:var(--link);border-color:var(--link);color:var(--page)}
.linkbtn{font:inherit;font-size:15px;min-height:44px;background:none;border:none;padding:0;color:var(--link);text-decoration:underline;cursor:pointer}
.chips{display:flex;flex-wrap:wrap;gap:6px;font-size:13px}
.chip{border:1px solid var(--line);border-radius:4px;background:var(--panel);padding:4px 8px}
.chip.green{background:var(--ok-bg);color:var(--ok)}.ok{color:var(--ok)}.chip.amber{background:var(--warn-bg);color:var(--warn)}.chip.red{background:var(--without-bg);color:var(--without)}
.banner{background:var(--warn-bg);color:var(--warn);border-left:4px solid var(--warn);padding:12px 16px;font-weight:600}
.cards{display:grid;grid-template-columns:repeat(var(--n,3),minmax(0,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:20px;display:flex;flex-direction:column;gap:8px}
.cards .card{display:grid;grid-template-rows:subgrid;grid-row:span 3;align-content:start}
.card .k{font-weight:700;font-size:20px;line-height:1.25;text-wrap:balance}.card .n{font-size:28px;font-weight:700;line-height:1.1}
.card .who{margin:0;font-size:15px;color:var(--quiet)}.cards .who{text-wrap:balance}
.good{color:var(--with)}.bad{color:var(--without)}.neutral{color:var(--text)}.none{color:var(--quiet)}
.scroll{overflow-x:auto}
.t{border-collapse:collapse;width:100%;min-width:940px;background:var(--panel);border:1px solid var(--line);font-size:14px}
.t th,.t td{border-bottom:1px solid var(--line);padding:10px 12px;text-align:left;vertical-align:top}
.t thead th{background:var(--soft);font-size:13px;font-weight:600}
.t td.m{white-space:nowrap;font-variant-numeric:tabular-nums}.t .sub{font-weight:400;font-size:12px;color:var(--quiet)}
.tasks{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.task{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:16px 20px;display:flex;flex-direction:column;gap:8px}
.task .lbl{font-size:14px;color:var(--quiet)}.task .n{font-size:28px;font-weight:700;line-height:1.1}
.bar{display:flex;gap:2px;height:10px}
ul.check{list-style:none;padding:0;margin:0;display:grid;gap:8px}ul.check label{display:flex;gap:10px;align-items:flex-start;font-size:15px}
ul.check input{width:18px;height:18px;margin-top:3px}
.toolbar{position:sticky;top:0;z-index:2;background:var(--page);padding:10px 0;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line)}
.case{display:flex;flex-direction:column;gap:14px}
.prompt{white-space:pre-wrap;background:var(--soft);border-left:4px solid var(--line);padding:12px 16px;font-size:15px}
.pairhead{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:baseline;font-weight:600}
.pairhead .judge{font-weight:400;font-size:14px;color:var(--quiet);max-width:720px}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.ans{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:20px;display:flex;flex-direction:column;gap:12px}
.ans.picked{outline:3px solid var(--link);outline-offset:-1px}
.ans .top{display:flex;justify-content:space-between;align-items:center;gap:8px}.ans .label{font-weight:700;font-size:18px}
.tag{font-size:13px;font-weight:600;border-radius:4px;padding:3px 8px;background:var(--soft)}
.tag.warn{background:var(--without-bg);color:var(--without)}
.ans pre{white-space:pre-wrap;font:inherit;margin:0;max-height:460px;overflow:auto}
.checks{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:13px}.checks .pass{color:var(--quiet)}.checks .fail{color:var(--without)}
.err{color:var(--without);font-size:14px}.hidden{display:none}
/* Blind until Reveal: .res is anything that shows how the skill did; .blindonly is what stands in for it. */
.blindonly{display:none}body.blind .blindonly{display:block}body.blind .res{display:none}
.blindnote{display:none;align-items:center;justify-content:space-between;gap:12px 28px;flex-wrap:wrap;background:var(--with-bg);border-left:4px solid var(--link);padding:16px 20px}
body.blind .blindnote{display:flex}
.blindnote .bn-msg{display:flex;flex-direction:column;gap:2px;max-width:600px}.blindnote b{font-size:17px}
.blindnote .bn-acts{display:flex;align-items:center;gap:12px 20px;flex-wrap:wrap}
footer{border-top:1px solid var(--line);padding-top:16px;display:flex;flex-direction:column;gap:6px}.credit{font-size:15px}
@media (max-width:860px){.cards{grid-template-columns:1fr}}
</style></head><body class="blind">
<div class="wrap">
<nav>
  <span class="wm">Skill or Skip <a class="by" href="https://www.youtube.com/@kirkclarkebuilds">by Kirk Clarke</a></span>
  <div class="links">
    <a class="res" href="#todo">Results</a><a class="res" href="#board">By model</a><a class="res" href="#tasks">By task</a><a href="#safety">Safety</a>
    <a class="pill primary" href="#blind">Try the blind test</a>
  </div>
</nav>

<header style="display:flex;flex-direction:column;gap:18px;max-width:1000px">
  <div class="ey">Skill test · __SKILL__ · __DATE__</div>
  <h1 class="res">__HEADLINE__</h1>
  <h1 class="blindonly">Pick the better answer in each pair.</h1>
  <p class="lead">__LEAD__</p>
  <div class="blindnote"><div class="bn-msg"><b>Blind test first</b><span>The results are hidden so they can't sway your picks. Choose the better answer in each pair, then press Reveal.</span></div>
    <div class="bn-acts"><a class="pill primary" href="#blind">Start the blind test</a><button class="linkbtn" id="skip">Skip and show results</button></div></div>
  <div class="chips" id="chips"></div>
  <div id="dry"></div>
</header>

<section id="todo" class="res"><div class="ey">Results</div><div class="cards" id="cards"></div></section>

<section id="board" class="res"><div class="ey">By model</div><div class="scroll" id="table"></div>
  <p class="note" id="boardnote"></p></section>

<section id="tasks" class="res"><div class="ey">By task · all models</div><div class="tasks" id="tasklist"></div>
  <p class="note">Skill won – lost, judged pairs. Blue: the answer with the skill won. Orange: the one without it won.</p></section>

<section id="safety"><div class="ey">Safety</div><div class="card" id="safetycard"></div></section>

<section id="blind">
  <div style="display:flex;flex-direction:column;gap:10px"><div class="ey">Blind test</div><h2>Which one sounds better?</h2>
  <p class="lead" style="font-size:16px">Each pair is the same model with and without the skill, in random order. Pick one in each pair, then reveal.</p></div>
  <div class="toolbar"><span class="meta" id="tally"></span><span style="display:flex;gap:8px"><button class="pill ghost" id="clear">Clear my picks</button><button class="pill primary" id="reveal">Reveal</button></span></div>
  <div id="cases" style="display:flex;flex-direction:column;gap:48px"></div>
</section>

<footer><span class="credit">Made with <a href="https://github.com/kclarkedesign/skill-or-skip">Skill or Skip</a>, a free tool by Kirk Clarke. See it in use on <a href="https://www.youtube.com/@kirkclarkebuilds">his YouTube channel</a>.</span><span class="note" id="foot"></span><span class="meta" id="runinfo"></span></footer>
</div>

<script>
const R = __DATA__;
const BOARD = __BOARD__;
const TASKS = __TASKS__;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const store = { get(k){ try { return JSON.parse(localStorage.getItem(k)) } catch { return null } },
                set(k,v){ try { localStorage.setItem(k, JSON.stringify(v)) } catch {} } };
const KEY = "skill-or-skip:" + R.skill + ":" + R.ran_at;
let picks = store.get(KEY) || {}, revealed = false;

const S = R.safety;
const scanText = {red: "safety scan: red", amber: "safety scan: amber", green: "safety scan: green"}[S.verdict];
document.getElementById("chips").innerHTML =
  (R.source && (R.source.remote || R.source.commit) ? `<span class="chip">${esc((R.source.remote || "commit").replace(/^https?:\/\/(www\.)?github\.com\//, "").replace(/\.git$/, ""))}${R.source.commit ? " @ " + esc(R.source.commit.slice(0, 7)) : ""}</span>` : "") +
  `<span class="chip">${R.judge ? "judge: " + esc(R.judge) : "no judge: checks only"}</span>` +
  (R.judge_agreement || []).map(a => `<span class="chip res">${esc(a.judge)} disagrees on ${a.differ} of ${a.pairs} pairs</span>`).join("") +
  `<span class="chip ${S.verdict}">${scanText}</span>`;
if (R.dry_run) document.getElementById("dry").innerHTML = '<div class="banner">Dry run: no model was called. Every answer and verdict below is a placeholder that tests the plumbing.</div>';

// Results: one card per outcome. Cards share one row grid (subgrid), so titles, counts and names line up across cards.
const ORDER = ["good", "bad", "neutral", "none"];
const groups = {};
for (const b of BOARD) { const k = b.tone === "none" && b.advice.startsWith("Couldn't test") ? "Couldn't test" : b.advice;
  (groups[k] = groups[k] || {advice: k, tone: b.tone, rows: []}).rows.push(b); }
const gs = Object.values(groups).sort((a, b) => ORDER.indexOf(a.tone) - ORDER.indexOf(b.tone));
const wlSum = rows => rows.reduce((s, b) => { const c = b.forced_judge.with + b.forced_judge.without ? b.forced_judge : b.natural;
  return [s[0] + c.with, s[1] + c.without]; }, [0, 0]);
document.getElementById("cards").style?.setProperty("--n", gs.length > 4 ? 3 : gs.length);
document.getElementById("cards").innerHTML = gs.map(g => { const [w, l] = wlSum(g.rows);
  return `<div class="card"><span class="k ${g.tone}">${esc(g.advice)}</span>
    <span class="n">${g.rows.length} ${g.rows.length === 1 ? "model" : "models"}</span>
    <p class="who">${g.rows.map(b => esc(b.name)).join(", ")}${w + l ? ` · skill won ${w}, lost ${l}` : ""}</p></div>`; }).join("");

// By model
const money = c => c == null ? "–" : "$" + c.toFixed(c < 0.01 ? 4 : c < 1 ? 3 : 2);
const wl = c => c.with + c.without + c.tie ? `${c.with} / ${c.without}${c.tie ? ` · ${c.tie} tie` : ""}` : "–";
const arrow = (a, b, f = x => x ?? "–") => `${f(a)} → ${f(b)}`;
document.getElementById("table").innerHTML = `<table class="t"><thead><tr><th scope="col">Model</th><th scope="col">Result</th>
  <th scope="col">Uses it on its own</th><th scope="col">Skill won / lost</th>${R.forced_arm ? '<th scope="col">By name</th>' : ""}
  <th scope="col">Checks, without → with</th><th scope="col">Words</th><th scope="col">Seconds</th><th scope="col">Per answer</th></tr></thead><tbody>` +
  BOARD.map(b => `<tr><th scope="row">${esc(b.name)}<div class="sub">${esc(b.model)}${b.used ? " · " + esc(b.used) : ""}</div></th>
    <td><b class="${b.tone}">${esc(b.advice)}</b>${b.no_answer && b.tone !== "none" ? `<div class="sub">${b.no_answer} empty replies left out</div>` : ""}</td>
    <td class="m">${esc(b.loads)}</td>
    <td class="m">${wl(b.natural)}${b.natural.not_loaded ? `<div class="sub">${b.natural.not_loaded} skipped: not used</div>` : ""}</td>
    ${R.forced_arm ? `<td class="m">${wl(b.forced_judge)}${b.forced_judge.not_loaded ? `<div class="sub">${b.forced_judge.not_loaded} skipped: not used</div>` : ""}</td>` : ""}
    <td class="m">${arrow(b.without.checks, b.skill.checks)}</td><td class="m">${arrow(b.without.words, b.skill.words)}</td>
    <td class="m">${arrow(b.without.seconds, b.skill.seconds)}</td>
    <td class="m">${b.without.cost == null && b.skill.cost == null ? (b.skill.tokens ? b.skill.tokens.toLocaleString() + " tokens" : "–") : arrow(b.without.cost, b.skill.cost, money)}
      ${b.with.failed + b.without.failed + b.forced.failed ? `<div class="sub bad">${b.with.failed + b.without.failed + b.forced.failed} failed</div>` : ""}</td></tr>`).join("") +
  "</tbody></table>";
document.getElementById("boardnote").textContent =
  "Skill won / lost: the skill is installed and the model decides whether to use it; pairs where it didn't are not counted. " +
  (R.forced_arm ? "By name: the prompt says to use the skill. " : "") +
  "Routes other than Claude Code always load it. A verdict needs 3 judged pairs. Cost is at API prices; on a plan it comes out of your limits, not a bill.";

// By task
document.getElementById("tasklist").innerHTML = TASKS.map(t => { const n = t.with + t.without;
  const col = !n ? "var(--quiet)" : t.with > t.without ? "var(--with)" : t.without > t.with ? "var(--without)" : "var(--text)";
  return `<div class="task"><div class="lbl">${esc(t.case)}</div><div class="n" style="color:${col}">${n ? `${t.with} – ${t.without}` : "–"}</div>
    <div class="bar"><div style="flex:${t.with};background:var(--with)"></div><div style="flex:${t.without};background:var(--without)"></div></div></div>`; }).join("");

// Safety
const scripts = S.files.filter(f => f.kind === "script").length, hidden = S.files.filter(f => f.hidden).length;
const verdictLong = {red: "Red: read the flagged lines before going further", amber: "Amber: it runs or fetches things", green: "Green: no pattern hits"}[S.verdict];
document.getElementById("safetycard").innerHTML =
  `<span class="k ${S.verdict === "green" ? "ok" : S.verdict === "red" ? "bad" : "neutral"}">${verdictLong}</span>
   <p class="who">${S.files.length} file(s), ${scripts} script(s), ${hidden} hidden. ${Object.keys(S.domains).length ? "Domains: " + Object.keys(S.domains).map(esc).join(", ") + "." : "No URLs."}
   A clean scan is not a pass: plain-English instructions can still do harm, so read the skill.</p>
   <p class="who">License: ${S.license ? esc(S.license.kind) + (S.license.file ? " (" + esc(S.license.file) + ")" : "") : "not checked in this run"}.${!S.license || S.license.file ? "" : " Without a license file you can try it, but not copy, change or share it."}</p>` +
  (S.findings.length ? `<div class="scroll"><table class="t findings" style="min-width:640px"><thead><tr><th>Severity</th><th>What</th><th>Where</th><th>Line</th></tr></thead><tbody>` +
    S.findings.map(f => `<tr><td class="${f.severity === "high" ? "bad" : "neutral"}">${esc(f.severity)}</td><td>${esc(f.label)}</td><td class="m">${esc(f.file)}${f.line ? ":" + f.line : ""}</td><td>${esc(f.excerpt)}</td></tr>`).join("") + "</tbody></table></div>" : "") +
  `<div class="ey" style="margin-top:8px">Checklist, yours to tick</div><ul class="check">` +
  ["I read every file, not just SKILL.md", "Nothing reads keys, cookies, ~/.ssh or .env", "Nothing edits CLAUDE.md, settings, hooks or MCP config",
   "Every script and install is one I'd run myself", "Every URL is one I recognise", "The description matches what the body actually does",
   "It came from the original author's repo, and I noted the commit", "The license allows what I plan to do with it (try, copy, share)"].map((t, i) => { const k = KEY + ":chk:" + i;
     return `<li><label><input type="checkbox" data-k="${esc(k)}" ${store.get(k) ? "checked" : ""}> ${esc(t)}</label></li>`; }).join("") + "</ul>";
document.querySelectorAll("input[data-k]").forEach(el => el.onchange = () => store.set(el.dataset.k, el.checked));

// Blind test
const NAME = Object.fromEntries(BOARD.map(b => [b.model, b.name]));
function seededFlip(s){ let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0; return (h & 1) === 1; }
function answer(run, label, key, side, judgeWinner){
  if (!run) return `<div class="ans"><span class="label">${label}</span><span class="note">missing</span></div>`;
  const real = {with: "With the skill", forced: "With the skill, by name", without: "Without the skill"}[run.mode];
  const won = judgeWinner && judgeWinner !== "tie" && ((judgeWinner === "with") === (run.mode !== "without"));
  const checks = (run.checks || []).map(c => `<span class="${c.passed ? "pass" : "fail"}">${c.passed ? "✓" : "✗"} ${esc(c.type)}: ${esc(c.detail)}</span>`).join("");
  return `<div class="ans ${picks[key] === side ? "picked" : ""}" data-pair="${esc(key)}" data-side="${side}">
    <div class="top"><span class="label" data-real="${real}">${revealed ? real : label}</span>
      ${revealed && won ? '<span class="tag">Judge’s pick</span>' : ""}${revealed && run.no_answer ? '<span class="tag warn">No real answer</span>' : ""}</div>
    ${run.error ? `<div class="err">${esc(run.error)}</div>` : `<pre>${esc(run.output)}</pre>`}
    <div class="${revealed ? "" : "hidden"}" style="display:${revealed ? "flex" : "none"};flex-direction:column;gap:8px"><div class="checks">${checks}</div>
      <div class="meta">${run.model_used ? esc(run.model_used) + " · " : ""}${(run.output || "").split(/\s+/).filter(Boolean).length} words · ${run.seconds ?? "?"}s · ${money(run.cost_usd)}${run.triggered == null ? "" : run.triggered ? " · loaded the skill" : " · didn't load the skill"}</div></div>
    <button class="pill ghost" data-pick style="align-self:flex-start">${picks[key] === side ? "Your pick" : "Pick " + label}</button></div>`;
}
function render(){
  document.body.classList.toggle("blind", !revealed);
  const out = [];
  for (const c of R.tests.cases) {
    out.push(`<div class="case"><div class="ey">${esc(c.id)}</div><div class="prompt">${esc(c.prompt)}</div>`);
    for (const m of R.models) for (let rep = 0; rep < R.repeats; rep++) {
      const find = mode => R.runs.find(r => r.case === c.id && r.model === m && r.repeat === rep && r.mode === mode);
      for (const arm of ["with", "forced"]) {
        if (!find(arm)) continue;
        const key = [c.id, m, rep, arm].join("|"), flip = seededFlip(key);
        const [a, b] = flip ? [find(arm), find("without")] : [find("without"), find(arm)];
        const j = (R.judgments || []).find(x => x.case === c.id && x.model === m && x.repeat === rep && (x.arm || "with") === arm);
        const jtxt = !j ? "" : j.error ? `Judge failed: ${esc(j.error)}` : `Judge: ${j.winner === "tie" ? "a tie" : j.winner === "with" ? "the skill version won" : "the version without the skill won"}. ${esc(j.reason)}`;
        const armName = find("forced") ? (arm === "forced" ? " · by name" : " · installed") : "";
        const skipped = find(arm).triggered === false ? " · not counted: the skill wasn't loaded" : "";
        out.push(`<div class="pairhead"><span>${esc(NAME[m] || m)}${R.repeats > 1 ? ` · run ${rep + 1}` : ""}${armName}<span class="note">${revealed ? skipped : ""}</span></span>${revealed && jtxt ? `<span class="judge">${jtxt}</span>` : ""}</div>
          <div class="pair">${answer(a, "A", key, "A", j && j.winner)}${answer(b, "B", key, "B", j && j.winner)}</div>`);
      }
    }
    out.push("</div>");
  }
  document.getElementById("cases").innerHTML = out.join("");
  document.querySelectorAll("[data-pick]").forEach(btn => btn.onclick = () => {
    const el = btn.closest(".ans"); picks[el.dataset.pair] = el.dataset.side; store.set(KEY, picks); render(); });
  tally();
}
function tally(){
  let mine = 0, total = 0;
  for (const [key, side] of Object.entries(picks)) {
    const el = document.querySelector(`.ans[data-pair="${CSS.escape(key)}"][data-side="${side}"] .label`);
    if (!el) continue; total++; if (el.dataset.real.startsWith("With the skill")) mine++;
  }
  document.getElementById("tally").textContent = total ? (revealed ? `You picked the skill version ${mine} of ${total} times.` : `${total} pick(s) made. Reveal to see how they line up.`) : "Pick the better answer in each pair, then reveal.";
}
document.getElementById("reveal").onclick = () => { revealed = !revealed;
  document.getElementById("reveal").textContent = revealed ? "Back to blind" : "Reveal"; render(); };
document.getElementById("skip").onclick = () => document.getElementById("reveal").click();
document.getElementById("clear").onclick = () => { picks = {}; store.set(KEY, picks); render(); };
document.getElementById("foot").textContent = `${R.repeats} run(s) per prompt: an early signal, not a final ranking. Each verdict compares two answers from the same model, so which company the judge comes from matters less.`;
document.getElementById("runinfo").textContent = `Ran ${R.ran_at} · ${R.models.length} models · ${R.tests.cases.length} prompts${R.source && R.source.commit ? " · skill commit " + R.source.commit.slice(0, 8) : ""}`;
render();
</script></body></html>"""


def build_page(results: dict) -> str:
    rows = scoreboard(results)
    # Embedded as JSON inside <script>. Every "<" becomes \u003c (still the same string to JavaScript): "</script>" would
    # end the block, and "<!--<script>" would put the HTML parser in a state where the real closing tag no longer does.
    as_js = lambda obj: json.dumps(obj).replace("<", "\\u003c")
    cases, reps = len(results["tests"]["cases"]), results["repeats"]
    lead = (f"{len(results['models'])} models, {cases} of your prompts, {reps} run{'s' if reps != 1 else ''} each, "
            "answered with and without the skill.")
    if results.get("forced_arm"):
        lead += " Claude models also ran once told to use it."
    lead += " A blind judge compared every pair from the same model." if results.get("judge") else " No judge: checks only."
    fills = {
        "TITLE": html.escape(f"Skill test: {results['skill']}"),
        "SKILL": html.escape(results["skill"]),
        "DATE": html.escape(str(results.get("ran_at", ""))[:10]),
        "HEADLINE": html.escape(headline(rows)),
        "LEAD": html.escape(lead),
        "BOARD": as_js(rows),
        "TASKS": as_js(by_task(results)),
        "DATA": as_js({**results, "judge_agreement": judge_agreement(results)}),
    }
    # One pass over the template. Chained replace() calls would search each inserted value for the later
    # markers too, so a skill named "x__DATA__" (its name is untrusted) would pull the whole results JSON into the page.
    return re.sub("__(" + "|".join(fills) + ")__", lambda m: fills[m.group(1)], PAGE)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path, help="the folder run wrote, after grade")
    run_dir = ap.parse_args().run_dir
    out = run_dir / "report.html"
    out.write_text(build_page(json.loads((run_dir / "results.json").read_text(encoding="utf-8"))), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
