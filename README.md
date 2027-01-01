# Skill or Skip

A small tool for testing AI skills before you install them.

By Kirk Clarke. I test skills like this on [my YouTube channel](https://www.youtube.com/@kirkclarkebuilds).

A skill is essentially a text file of instructions an AI can read before it answers. A lot of them get shared with big claims, and I wanted a way to check for myself. So this does two things:

1. **Is it safe?** It scans every file in the skill and shows you anything worth a closer look, like scripts, downloads, or something reading your passwords or keys. It never runs what's inside.
2. **Does it help?** It gives your own prompts to each AI model twice, with the skill and without it. Then you pick the better answer without knowing which is which.

This is the tester from my Skill or Skip videos. The prompts and results from each video are in [`videos/`](videos/).

| Video | Skill | How it went |
|---|---|---|
| [1. I tested a viral Claude skill on 7 AI models](https://youtu.be/EvHrK9EF8l0) | [`anti-ai-writing`](videos/01-anti-ai-writing/) by Artem Novitckii | Mostly a coin flip |

## What you need

- Python 3.10 or newer. There's nothing else to install for the tester itself.
- At least one AI you can run from the command line: Claude Code, Codex (ChatGPT), GitHub Copilot, Gemini or a local model with Ollama. It uses the plan you're already signed in to. API keys work too.

On Windows, read [`WINDOWS.md`](WINDOWS.md) first and type `py` wherever you see `python3`.

## Try it for free first

This is a practice run. It doesn't call any AI, so it costs nothing and the answers are placeholders. It just shows you how it works.

```bash
git clone https://github.com/kclarkedesign/skill-or-skip
cd skill-or-skip

# Get a skill to test. This only downloads it, it doesn't install it.
git clone --depth 1 https://github.com/artemnovitckii/content-skills ../content-skills

python3 scripts/scan.py ../content-skills/anti-ai-writing
python3 scripts/run.py --skill ../content-skills/anti-ai-writing --tests examples/anti-ai-writing.tests.json --models dry-run:a dry-run:b --out runs/practice
python3 scripts/grade.py runs/practice --judge dry-run:judge
python3 scripts/report.py runs/practice
```

Then open `runs/practice/report.html` in your browser.

## Run a real test

Same steps, with real models:

```bash
python3 scripts/run.py --skill ../content-skills/anti-ai-writing --tests examples/anti-ai-writing.tests.json --models claude-code:haiku claude-code:sonnet --repeats 2 --out runs/first
python3 scripts/grade.py runs/first --judge codex:default
python3 scripts/report.py runs/first
```

That's 36 answers and up to 24 judge calls, and they count toward your plan's limits. The judge is another AI that picks the better answer in each pair, also without knowing which one had the skill. If you don't have Codex, use `--judge claude-code:opus`, or `--no-judge` to only pick for yourself.

To test your own prompts, copy a file from [`examples/`](examples/) and change the prompts to things you'd actually write. [`SKILL.md`](SKILL.md) lists every model you can use and how to sign in to each one.

## Or install it as a command

If you have [uv](https://docs.astral.sh/uv/), you can skip the download and use `uvx skill-or-skip` instead:

```bash
uvx skill-or-skip example
uvx skill-or-skip scan path/to/skill
uvx skill-or-skip run --skill path/to/skill --tests my-skill.tests.json --out runs/first
uvx skill-or-skip grade runs/first --judge codex:default
uvx skill-or-skip report runs/first
```

`example` saves a tests file for you to change. `pip install skill-or-skip` works too.

## Or have Claude run it

The tester is also a skill. Put this folder in `~/.claude/skills/skill-or-skip` and ask Claude Code to "test this skill before I install it" with a link. Read through it first, same as you would with anyone else's.

## Reading the report

The report opens with the results hidden so they can't sway you. Pick the better answer in each pair, then press **Reveal**.

| Result | What it means |
|---|---|
| Did better with it | The answers with the skill won more often |
| Did better without it | The answers without the skill won more often. It doesn't mean the model never used it |
| No clear difference | About even |
| Not enough runs to say | Fewer than 3 pairs were judged |
| Couldn't test | The model never gave a real answer |

## What it can't tell you

- A few prompts and a couple of runs is an early signal, not a ranking of every model. The same prompt can go the other way the next day.
- A clean scan doesn't mean a skill is safe. Harmful instructions can be written in plain English, so read the skill yourself.
- A test that finishes isn't always a test that worked. It got me in the first video, so read the answers too.

## License

The code is [MIT](LICENSE), so you can use it, change it and share it as long as you keep the license with it. That covers the code, not the Skill or Skip name.

The skills I test belong to the people who made them, so I link to them instead of copying them here.
