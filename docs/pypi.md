# Skill or Skip

Test AI skills before you install them. By Kirk Clarke.

A skill is a text file of instructions an AI can read before it answers. This checks two things:

1. **Is it safe?** It scans every file in the skill and shows you anything worth a closer look. It never runs what's inside.
2. **Does it help?** It gives your own prompts to each AI model with the skill and without it. Then you pick the better answer without knowing which is which.

```bash
uvx skill-or-skip example
uvx skill-or-skip scan path/to/skill
uvx skill-or-skip run --skill path/to/skill --tests my-skill.tests.json --out runs/first
uvx skill-or-skip grade runs/first --judge codex:default
uvx skill-or-skip report runs/first
```

`uvx` comes with [uv](https://docs.astral.sh/uv/). You can also run `pip install skill-or-skip` and leave `uvx` off.

It uses the AI plans you're already signed in to (Claude Code, Codex, GitHub Copilot, Gemini) or a local model with Ollama. Runs count toward your plan's limits. To try it for free first, add `--models dry-run:a` to `run` and `--judge dry-run:judge` to `grade`.

The full guide, and the prompts and results from each video, are on GitHub: **[kclarkedesign/skill-or-skip](https://github.com/kclarkedesign/skill-or-skip)**. See it in use on [YouTube](https://www.youtube.com/@kirkclarkebuilds).

MIT. Copyright (c) 2026 Kirk Clarke.
