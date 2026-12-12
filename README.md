# agent-skills

> **This repository is public.** Anything committed here is visible to everyone. It is a growing collection of agent skills; more will be added.

Skills in the open [Agent Skills](https://agentskills.io) format (`SKILL.md` + scripts). They work in Claude Code, and in any agent that reads skills from a folder (Codex, Cursor, Gemini CLI, …) or can run a shell command.

| Skill | What it does |
|---|---|
| [pdf-read](skills/pdf-read/SKILL.md) | PDF → `text.md` + extracted images + PNG renders of scanned pages, in a cache that expires after 24 h. macOS / Linux / Windows; needs only `uv`. |

## Install

Installs into `~/.agents/skills` (read by Codex, Gemini CLI and other agents) and, if Claude Code is present, `~/.claude/skills`. Installs [uv](https://docs.astral.sh/uv/) (one static binary, no admin, no Python needed) if it is missing.

macOS / Linux:

```bash
curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1 | iex
```

One skill only:

```bash
curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh -s -- pdf-read
```

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1))) pdf-read
```

Options (environment variables): `SKILLS_DIRS` other target folders (`:`-separated on macOS/Linux, `;` on Windows) · `REF` a tag/commit instead of `main`.

Prefer to read before you run? Download `install.sh` / `install.ps1`, inspect it, then run it locally.

Manual: copy `skills/<name>/` into your agent's skills folder and install uv yourself (`brew install uv`, `winget install astral-sh.uv`, or the uv installer).

## Test

```bash
uv run --script skills/pdf-read/tests/test_pdf_read.py
```

Real-world check (downloads 4 public PDFs, ~25 MB, sha256-pinned, never committed; derives a phone scan, rotated page and truncated file):

```bash
uv run --script skills/pdf-read/tests/corpus.py
```

CI runs the tests and both installers on Ubuntu, macOS and Windows (PowerShell 5.1 and 7), plus the real-world corpus; it is manual-trigger only (Actions → test → Run workflow).

## License

MIT
