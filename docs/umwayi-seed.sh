#!/bin/bash
# umwayi-seed.sh: copy the personal files of an umwayi root to a project's Volume on Modal, through the terminal.
#
# The files that stay out of git (the queue, agents.yaml, autonomy.yaml, rules.yaml, units.yaml, main-goal.md, memory/, the logbook files) are
# copied into the folder /seed/ of the project's Volume with `modal volume put`. The next slice puts them in the project's
# root once, and never over a file that is there (deploy/seed.py, docs/modal-seed-and-sync.md).
#
# usage: bash docs/umwayi-seed.sh --project ID [--root DIR] [--with-state] [--again] [--go]
#   --project ID   a project of deploy/projects.json (the file named by UMWAYI_PROJECTS when that is set)
#   --root DIR     the local umwayi root to copy from (default: the folder you are in)
#   --with-state   also copy .umwayi/ (state; it can be large)
#   --again        a seed was copied before: replace the files and ask the next slice to stage them once more
#   --go           do it. Without --go this is a dry run: it prints names and sizes (never contents) and the commands.
# MODAL_BIN names the modal program (default ~/umwayi-modal-venv312/bin/modal). Nothing here prints a file's contents.
# G-0376: copying a seed spends nothing. The two steps the next slice may take from it, the main goal pass and the queue goal
# starts, stay off until you turn each on, one at a time, in the project shell: python3 -m deploy.container switch ID seed_goal on
# (and seed_queue). Say go first: each spends requests of your subscriptions (docs/modal-deploy.md, the switch table).
set -u
usage="usage: bash docs/umwayi-seed.sh --project ID [--root DIR] [--with-state] [--again] [--go]"
project=""
root="$PWD"
with_state=0
again=0
go=0
while [ $# -gt 0 ]; do
  case "$1" in
    --project) [ $# -ge 2 ] || { echo "$usage" >&2; exit 64; }; project="$2"; shift 2 ;;
    --root) [ $# -ge 2 ] || { echo "$usage" >&2; exit 64; }; root="$2"; shift 2 ;;
    --with-state) with_state=1; shift ;;
    --again) again=1; shift ;;
    --go) go=1; shift ;;
    *) echo "umwayi-seed: unknown word: $1" >&2; echo "$usage" >&2; exit 64 ;;
  esac
done
[ -n "$project" ] || { echo "$usage" >&2; exit 64; }
root="$(cd "$root" 2>/dev/null && pwd)" || { echo "umwayi-seed: the root folder does not exist" >&2; exit 64; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$here" || exit 1
modal_bin="${MODAL_BIN:-$HOME/umwayi-modal-venv312/bin/modal}"

info="$(python3 -m deploy.seed info "$project")" || { echo "umwayi-seed: no such project in the projects file: $project" >&2; exit 2; }
volume="$(printf '%s\n' "$info" | sed -n 's/^volume=//p')"
queue="$(printf '%s\n' "$info" | sed -n 's/^queue_file=//p')"
[ -n "$volume" ] && [ -n "$queue" ] || { echo "umwayi-seed: the project has no volume or queue file" >&2; exit 2; }

plan_args=(--root "$root" --queue-file "$queue")
[ "$with_state" = 1 ] && plan_args+=(--with-state)
plan="$(python3 -m deploy.seed plan "${plan_args[@]}")"
plan_rc=$?
[ "$plan_rc" = 64 ] && { echo "umwayi-seed: the plan was refused" >&2; exit 64; }

files=0
bytes=0
tops=()
while IFS=' ' read -r kind size rel; do
  [ "$kind" = "file" ] || continue
  files=$((files + 1))
  bytes=$((bytes + size))
  top="${rel%%/*}"
  seen=0
  for t in "${tops[@]+"${tops[@]}"}"; do [ "$t" = "$top" ] && seen=1; done
  [ "$seen" = 0 ] && tops+=("$top")
done <<< "$plan"

if [ "$go" = 0 ]; then
  echo "umwayi-seed: DRY RUN. Nothing is copied. Names and sizes only; no file is read."
fi
echo "project $project, Volume $volume, queue file $queue, from the root you named"
printf '%s\n' "$plan" | sed 's/^/  /'
echo "umwayi-seed: $files files, $bytes bytes"
if [ "$plan_rc" != 0 ]; then
  echo "umwayi-seed: some entries are refused (symlink, kind, too_big, too_many, too_large). Fix them, then run it again." >&2
  exit 2
fi
if [ "$files" = 0 ]; then
  echo "umwayi-seed: nothing to seed in that root" >&2
  exit 1
fi

force=()
[ "$again" = 1 ] && force=(--force)
cmds=()
for top in "${tops[@]}"; do
  cmds+=("volume put ${force[*]+"${force[*]} "}$volume $root/$top /seed/$top")
done
[ "$again" = 1 ] && cmds+=("volume put --force $volume <an empty file> /seed/.again")
for c in "${cmds[@]}"; do echo "  modal $c"; done

if [ "$go" = 0 ]; then
  echo "umwayi-seed: this was a dry run. Add --go to copy."
  exit 0
fi
[ -x "$modal_bin" ] || { echo "umwayi-seed: the modal program was not found at $modal_bin (set MODAL_BIN)" >&2; exit 1; }
for top in "${tops[@]}"; do
  "$modal_bin" volume put ${force[@]+"${force[@]}"} "$volume" "$root/$top" "/seed/$top" || { echo "umwayi-seed: the copy of $top failed" >&2; exit 1; }
done
if [ "$again" = 1 ]; then
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/umwayi-seed.XXXXXX")" || exit 1
  : > "$tmp/again"
  "$modal_bin" volume put --force "$volume" "$tmp/again" "/seed/.again" || { rm -rf "$tmp"; echo "umwayi-seed: the marker failed" >&2; exit 1; }
  rm -rf "$tmp"
fi
echo "umwayi-seed: copied. The next slice puts these files in the project's root, once, and never over a file that is there."
echo "umwayi-seed: to give each helper its context and code map up front, run: python3 -m umwayi.orient warm (a dry run; add --go to run it)."
