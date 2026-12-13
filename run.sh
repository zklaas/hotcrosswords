#!/usr/bin/env bash
# Hot Cross Words launcher.
# Usage: hot-cross-words [PUZZLE.json]   -> the window (on PUZZLE.json, or a new puzzle)
#        hot-cross-words --check         -> offline checks (no Docker or Claude needed)
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
PY="${HOT_CROSS_WORDS_PYTHON:-python3}"
case "${1:-}" in
  --check) shift; QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" exec "$PY" "$HERE/_hcw_check.py" "$@" ;;
  *)       exec "$PY" "$HERE/hot_cross_words.py" "$@" ;;
esac
