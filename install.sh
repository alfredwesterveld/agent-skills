#!/bin/sh
# Install skills from this repo for Claude Code and other agents (macOS / Linux).
#   curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh
#   curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh -s -- pdf-read
# No arguments = all skills.
# Targets: ~/.agents/skills, plus ~/.claude/skills if ~/.claude exists.
#   SKILLS_DIRS="dir1:dir2" (colon-separated) overrides them.
# REF=<tag|branch|commit> installs that version instead of main.
# AGENT_SKILLS_SRC=/path/to/checkout installs from a local copy instead of GitHub (used by CI).
# Everything runs inside main(), called on the last line: a cut-off download runs nothing.
set -eu

main() {
  repo="alfredwesterveld/agent-skills"
  ref="${REF:-main}"
  if [ -n "${SKILLS_DIRS:-}" ]; then
    dirs="$SKILLS_DIRS"
  else
    dirs="$HOME/.agents/skills"
    [ -d "$HOME/.claude" ] && dirs="$HOME/.claude/skills:$dirs"
  fi

  for n in "$@"; do
    case "$n" in
      . | .. | *[!A-Za-z0-9._-]*) echo "invalid skill name: $n" >&2; exit 1 ;;
    esac
  done

  if ! command -v uv >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/uv" ]; then
    echo "uv not found; installing it (single binary, user-level): https://astral.sh/uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi

  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  if [ -n "${AGENT_SKILLS_SRC:-}" ]; then
    src="$AGENT_SKILLS_SRC/skills"
  else
    curl -LsSf "https://codeload.github.com/$repo/tar.gz/$ref" | tar -xz -C "$tmp"
    src="$tmp/$(ls "$tmp")/skills"
  fi

  [ $# -gt 0 ] || set -- $(ls "$src")
  old_ifs=$IFS
  IFS=:
  for d in $dirs; do
    IFS=$old_ifs
    mkdir -p "$d"
    for n in "$@"; do
      [ -d "$src/$n" ] || { echo "unknown skill: $n" >&2; exit 1; }
      rm -rf "${d:?}/$n"
      cp -R "$src/$n" "$d/$n"
      echo "installed $n -> $d/$n"
    done
  done
  IFS=$old_ifs

  if ! command -v uv >/dev/null 2>&1; then
    echo "note: uv is in ~/.local/bin but not on PATH in this shell; open a new terminal (or: export PATH=\"\$HOME/.local/bin:\$PATH\")."
  fi
  echo "done. Restart your agent so it picks up new skills."
}

main "$@"
