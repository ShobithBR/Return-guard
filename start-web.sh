#!/usr/bin/env sh
# Starts the returnguard examiner web app. Press Ctrl+C to stop.
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then exec python3 -m returnguard serve "$@"; else exec python -m returnguard serve "$@"; fi
