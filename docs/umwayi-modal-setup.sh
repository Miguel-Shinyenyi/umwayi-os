#!/bin/bash
# Make a clean Modal client environment on the owner's Mac. Handed over: repo umwayi-os, path docs/umwayi-modal-setup.sh, new.
#
# Usage:
#   bash docs/umwayi-modal-setup.sh            make ~/umwayi-modal-venv312 and install modal==1.7.1 in it
#   bash docs/umwayi-modal-setup.sh --fresh    first delete that one folder, then make it again
#   bash docs/umwayi-modal-setup.sh --dry      print what it would do and change nothing
#
# It installs exactly one package at one version and refuses any other word on the command line, so a stray word can
# never become a second package. It never opens ~/.modal.toml; it only tightens that file's permissions.
set -eu

VENV="$HOME/umwayi-modal-venv312"
PY="/opt/homebrew/bin/python3.12"
fresh=0
dry=0
for a in "$@"; do
  case "$a" in
    --fresh) fresh=1 ;;
    --dry) dry=1 ;;
    *) echo "refused: unknown word '$a'. Allowed: --fresh, --dry." >&2; exit 2 ;;
  esac
done

run() { if [ "$dry" -eq 1 ]; then echo "would run: $*"; else "$@"; fi; }

if [ "$dry" -eq 0 ] && [ ! -x "$PY" ]; then
  echo "Python 3.12 is not at $PY. Install it first with: brew install python@3.12" >&2
  exit 1
fi
if [ "$fresh" -eq 1 ] && [ -d "$VENV" ]; then
  echo "removing $VENV"
  run rm -rf "$VENV"
fi
run "$PY" -m venv "$VENV"
run "$VENV/bin/pip" install "modal==1.7.1"
if [ -f "$HOME/.modal.toml" ]; then run chmod 600 "$HOME/.modal.toml"; fi
if [ "$dry" -eq 0 ]; then "$VENV/bin/modal" --version; fi
echo "next: cd ~/workspace/umwayi-os && $VENV/bin/modal deploy deploy/modal_projects.py"
