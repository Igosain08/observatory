#!/usr/bin/env bash
# Make a standalone git repo of the demo notes app, for Observatory demo runs.
#
#   demo/make-repo.sh [DEST]      default: ~/projects/obs-demo
#
# DEST must not exist yet (or be an empty directory), and must not be inside this
# repo or any other git repo. Agents need a repo of their own to make worktrees
# from, so the demo is never nested inside the Observatory repo.
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
dest="${1:-$HOME/projects/obs-demo}"
dest_abs="$(python3 -c 'import os, sys; print(os.path.realpath(os.path.expanduser(sys.argv[1])))' "$dest")"

die() { echo "make-repo: $*" >&2; exit 1; }

if [ -e "$dest_abs" ] && [ -n "$(ls -A "$dest_abs" 2>/dev/null)" ]; then
  die "$dest_abs already exists and is not empty"
fi

# The nearest existing directory at or above DEST must not be inside a git repo.
probe="$dest_abs"
while [ ! -d "$probe" ]; do probe="$(dirname "$probe")"; done
if top="$(git -C "$probe" rev-parse --show-toplevel 2>/dev/null)"; then
  die "$dest_abs is inside the git repo $top; choose a path outside any repo"
fi

mkdir -p "$dest_abs"
(cd "$src" && tar cf - --exclude make-repo.sh --exclude __pycache__ --exclude notes.json .) \
  | (cd "$dest_abs" && tar xf -)

cd "$dest_abs"
git init -q -b main
git add -A
git commit -q -m "Notes app: store, JSON API, tests and docs"
echo "Demo repo ready: $dest_abs"
echo "Demo goal: obs plan \"add tags and search to notes\""
