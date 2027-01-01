# Running skill-or-skip on Windows

Part of [Skill or Skip](https://github.com/kclarkedesign/skill-or-skip) by [Kirk Clarke](https://www.youtube.com/@kirkclarkebuilds). Copyright (c) 2026 Kirk Clarke, MIT license.

Lessons from the first real runs on a Windows 11 laptop (December 2026). The scripts already handle the code-side ones; the setup ones are things you do once.

## How the work is split

- The model CLIs (Claude Code, Codex, Copilot, Antigravity, Ollama) use your own plan sign-ins, so the run happens on your computer, in your PowerShell. A cloud session can't use those logins.
- Keep everything in one folder, such as `C:\Users\<you>\dev\skill-or-skip-lab`: the scripts, the skill under test, its tests file, a `run-test.ps1` wrapper, and a `runs\` folder. Each run gets its own `runs\<name>-<date>-<time>\` with `scan.json`, `results.json`, `report.html` and a log.
- Copy `run-test.ps1` from this skill into the folder. It finds the scripts in `scripts\` or `skill\scripts\` next to it, and takes the skill and tests file as arguments, so one wrapper tests any skill.
- Start a run with `powershell -ExecutionPolicy Bypass -File .\run-test.ps1 -Skill <skill folder> -Tests <tests.json> -Models "a,b,c"` so the execution policy doesn't block the script.
- If you copy a skill into the folder instead of cloning it, add a `COMMIT.txt` with the commit and repo URL next to it.
- Note your plan usage (Claude usage page, ChatGPT usage page) before and after a run. That's the only way to see what a run cost on a plan.

## Setup, once per computer

| Tool | What to do | Check it works |
|---|---|---|
| Claude Code | Sign in with `claude` once. | `claude -p "Say ok"` |
| Codex (ChatGPT) | Sign in with `codex` once. Codex updates itself, so "default" can mean a new model next week. | `codex exec "Say ok"` |
| GitHub Copilot | Sign in with `copilot`, then `/login`. It ignores stdin, so skill-or-skip writes the task to `TASK.md` and tells Copilot to read it. | `copilot -p "Say ok" -s` |
| Gemini | Gemini CLI's Google sign-in no longer works for personal accounts ("This client is no longer supported"), so use the Antigravity CLI (`agy`) on the free tier instead. The installer puts it in `%LOCALAPPDATA%\agy\bin` and only new windows see it on PATH. Don't use `--mode plan` for tests: it writes a plan instead of answering. | In a new window: `agy -p "Say ok"` |
| Ollama (local) | No account needed for local models. Set the model folder in the app: **Settings → Model location**. Then `ollama pull <model>`. | `ollama list` |

### Ollama model folder

`setx OLLAMA_MODELS D:\...` sets the variable for programs started later, so a new PowerShell window shows the right value, but the Ollama desktop app, already running, keeps downloading to `C:\Users\<you>\.ollama\models`. The app's own **Model location** setting is what it actually uses. Set it there, and if a download already landed on C, move it or delete the C copy so it isn't stored twice.

## Problems the scripts now handle

- **npm `.cmd` shims mangle arguments.** Prompts with quotes, newlines or `%` got cut or changed when passed as arguments. Prompts now go to each CLI on stdin, and the CLI's full path is found first.
- **Text encoding.** Windows defaults to a legacy code page; every read, write and subprocess now uses UTF-8.
- **PowerShell function names ignore case.** A helper named `Py` that called `py` called itself until it crashed (CallDepthOverflow). The wrapper now finds Python's full path, skipping the Microsoft Store stub in `WindowsApps`.
- **`-File` passes `a,b,c` as one string.** The wrapper splits the models list on commas itself.
- **Missing folders.** The scan writes its JSON into a folder that may not exist yet; it now creates it.
- **Exit codes.** A red scan exits with 3 and a crash with 1, so the wrapper doesn't call a crash "unsafe".
- **Hidden prompts hang.** A CLI waiting on a login or permission prompt now times out after 300 seconds with a hint instead of hanging the run.

## Workflow lessons

- **Test each CLI by hand first** with a one-line "Say ok" before putting it in a run. Missing CLIs are skipped, but a CLI that's installed and not signed in wastes the timeout.
- **Ask for the bare answer.** End every test prompt with "Reply with only the ...". Otherwise some models add notes under the answer and lose the blind comparison for that alone.
- **Claude may not load the skill by itself.** Haiku never did, Sonnet rarely. That's why each Claude model runs three ways: without, installed, and called by name.
- **Two runs per prompt minimum.** One run per prompt gave a verdict ("Opus lost 3 of 3") that didn't hold up.
- **Codex usage needs `--json`.** Token counts come from its event stream; the model name doesn't, so note which model "default" was on the day.
- **Check the answers, not just the "ok" count.** A route can finish every run and still not answer: Copilot ignored the prompt on stdin and replied "no task was provided", and Antigravity in `--mode plan` wrote an implementation plan instead of the text. The report now marks those as "Couldn't test" instead of judging them.
- **Plan usage pages can't be read by a browser extension** on some sites (claude.ai settings refused it). A screenshot works.
