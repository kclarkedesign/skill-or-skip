# Video 1: anti-ai-writing

A Skill or Skip test by [Kirk Clarke](https://www.youtube.com/@kirkclarkebuilds).

**Watch the video:** [I tested a viral Claude skill on 7 AI models](https://youtu.be/EvHrK9EF8l0) (4:45)

The skill: [`anti-ai-writing`](https://github.com/artemnovitckii/content-skills/tree/1c6e909c975b15d80f6ffcb0e2b60904b7da6656/anti-ai-writing) by Artem Novitckii, MIT license. I found it through an Instagram post by @phanik.ig.

It's one of five skills that are meant to work together. The author's full pass is `storytelling` and `viral-hooks` first, then `dumbify`, then this one as the final filter, all in your own voice with `voice-dna`. I only tested this one by itself, so the full set could do better.

## The three prompts

1. A caption for a GTA 6 Short
2. The intro to a video script
3. A paragraph that already sounded like AI, to rewrite

The exact wording and the checks are in [`tests.json`](tests.json).

## Last round

Seven models, each prompt run twice, December 13, 2026. The judge was ChatGPT, and it didn't know which answer had the skill.

| Model | Used it on its own | Won – lost with the skill | Won – lost when told to use it |
|---|---|---|---|
| Claude Haiku | 0 of 6 | – | 3 – 3 |
| Claude Sonnet | 3 of 6 | 0 – 3 | 3 – 3 |
| Claude Opus | 4 of 6 | 2 – 2 | 3 – 3 |
| Gemini | always loaded | 3 – 3 | |
| ChatGPT | always loaded | 2 – 4 | |
| Copilot | always loaded | 2 – 4 | |
| Llama 3.2 3B, on my laptop | always loaded | 1 – 5 | |

For the Claude models, answers where Claude didn't use the skill aren't counted in the third column.

Across all three rounds, Haiku used the skill on its own 0 out of 15 times. When I told it to, the skill won 9 out of 12.

## See the answers and pick for yourself

Download [`last-round/report.html`](last-round/report.html) (the download button is at the top right of that page) and open it in your browser. It starts with the results hidden. It looks plainer than the one in the video, but the answers and results are the same.

## Every round

| File | What it is |
|---|---|
| [`results/round-1.json`](results/round-1.json) | First try, one run per prompt |
| [`results/round-2.json`](results/round-2.json) | Two runs per prompt |
| [`results/round-2-haiku-by-name.json`](results/round-2-haiku-by-name.json) | Haiku again, told to use the skill |
| [`results/round-3.json`](results/round-3.json) | Seven models. Copilot never got the prompt, and Gemini mostly wrote plans instead of answers |
| [`results/round-3-rerun.json`](results/round-3-rerun.json) | Copilot and Gemini again, after I fixed that |
| [`last-round/results.json`](last-round/results.json) | Round 3 with those two replaced by the rerun. This is what the table and report use |

The only thing I changed in these files is my Windows username, which showed up in one of Gemini's replies. I also added the skill's version, since I'd tested a copy that didn't record it.
