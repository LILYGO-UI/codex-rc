#!/bin/sh
# Start the Codex RC bridge service without opening a desktop window.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
CODEX_RC_HEADLESS=1 CODEX_RC_SKIP_DESKTOP=1 "$src/start.sh" "$@"
printf '%s\n' 'CODEX_RC_BRIDGE_READY'
