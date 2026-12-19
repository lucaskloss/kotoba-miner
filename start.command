#!/bin/bash
set -e
cd "$(dirname "$0")"
# Finder launches can omit Homebrew and the standalone uv installer from PATH.
export PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"
if ! command -v uv >/dev/null 2>&1; then
  echo "Install uv first: https://docs.astral.sh/uv/getting-started/installation/"
  read -r -p "Press Return to close." _
  exit 1
fi
exec uv run --locked app.py "$@"
