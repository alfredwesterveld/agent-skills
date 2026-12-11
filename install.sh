#!/bin/sh
# Install skills from this repo for Claude Code and other agents (macOS / Linux).
#   curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh
#   curl -LsSf https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.sh | sh -s -- pdf-read
# No arguments = all skills. SKILLS_DIRS="dir1 dir2" overrides the targets.
set -eu
REPO="alfredwesterveld/agent-skills"
DIRS="${SKILLS_DIRS:-$HOME/.claude/skills $HOME/.agents/skills}"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found; installing it (single binary, user-level): https://astral.sh/uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -LsSf "https://codeload.github.com/$REPO/tar.gz/refs/heads/main" | tar -xz -C "$tmp"
src="$tmp/$(ls "$tmp")/skills"

names="$*"
[ -n "$names" ] || names=$(ls "$src")
for d in $DIRS; do
  mkdir -p "$d"
  for n in $names; do
    [ -d "$src/$n" ] || { echo "unknown skill: $n" >&2; exit 1; }
    rm -rf "${d:?}/$n"
    cp -R "$src/$n" "$d/$n"
    echo "installed $n -> $d/$n"
  done
done
echo "done. Restart your agent so it picks up new skills."
