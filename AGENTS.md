# For AI assistants working in this repo

Skill or Skip is made by [Kirk Clarke](https://www.youtube.com/@kirkclarkebuilds). Keep his copyright lines, and the credit in the README and reports, when you change files.

**What this is:** a public tool that tests AI skills (safety scan, then answers with and without the skill), plus the prompts and results from the Skill or Skip videos.

- Changes go through a pull request. The owner merges.
- Run `python3 scripts/check.py` before pushing. It calls no models.
- Every script starts with the copyright and license lines (copy them from any file in `scripts/`).
- `src/skill_or_skip/` is only the `skill-or-skip` command. The work happens in `scripts/`, which also has to run without installing anything.
- To release, follow `docs/releasing.md`. Only the owner publishes.
- Standard library only, Python 3.10 and up.
- Everything here is public. No keys, logs, home-folder paths or other private details.
- Don't copy a tested skill into this repo. Link to the author's repo at the commit that was tested.
- Never change a result by hand. If a file in `videos/` had to be edited, say what changed in that video's README.
- Report labels describe what happened ("Did better without it"), not orders.
- README text is plain English for people who don't code.
- New video: add `videos/NN-skill-name/` with `README.md`, `tests.json`, `results/` and `last-round/`.
