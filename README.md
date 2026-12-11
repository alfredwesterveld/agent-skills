# agent-skills

> **This repository is public.** Anything committed here is visible to everyone. It is a growing collection of agent skills; more will be added.

Skills in the open [Agent Skills](https://agentskills.io) format (`SKILL.md` + scripts). They work in Claude Code, and in any agent that reads skills from a folder (Codex, Cursor, Gemini CLI, …) or can run a shell command.

| Skill | What it does |
|---|---|
| [pdf-read](skills/pdf-read/SKILL.md) | PDF → `text.md` + extracted images + PNG renders of scanned pages, in a cache that expires after 24 h. macOS / Linux / Windows; needs only `uv`. |

## Install

Installs into `~/.claude/skills` and `~/.agents/skills`, and installs [uv](https://docs.astral.sh/uv/) (one static binary, no admin, no Python needed) if it is missing.

macOS / Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1 | iex
```

One skill only: append `-s -- pdf-read` to the `sh` command. Other folders: set `SKILLS_DIRS` (space-separated on macOS/Linux, `;` on Windows).

Manual: copy `skills/<name>/` into your agent's skills folder and install uv yourself (`brew install uv`, `winget install astral-sh.uv`, or the uv installer).

## Test

```bash
uv run --script skills/pdf-read/tests/test_pdf_read.py
```

CI runs the same test on Ubuntu, macOS and Windows; it is manual-trigger only (Actions → test → Run workflow).

## License

MIT
