#!/bin/sh
# Start Codex sharing and Codex RC on Linux.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
rc="$HOME/.local/bin/codex-rc"

if [ ! -x "$rc" ]; then
    sh "$src/install.sh"
fi

cli=${CODEX_RC_CODEX_CLI:-${AGENT_RC_CODEX_CLI:-}}
if [ -z "$cli" ]; then
    codex_home=${CODEX_HOME:-$HOME/.codex}
    candidate="$codex_home/packages/standalone/current/bin/codex"
    if [ -x "$candidate" ]; then
        cli=$candidate
    fi
fi
if [ -z "$cli" ]; then
    cli=$(command -v codex || true)
fi
[ -n "$cli" ] || { echo 'Codex CLI was not found. Set CODEX_RC_CODEX_CLI.' >&2; exit 1; }

"$cli" app-server daemon start
"$rc" bridge --check

pair_bind=${CODEX_RC_PAIR_BIND:-${AGENT_RC_PAIR_BIND:-}}
if [ -n "$pair_bind" ]; then
    "$rc" pair start --bind "$pair_bind"
else
    "$rc" pair start
fi

if [ "${CODEX_RC_SKIP_DESKTOP:-${AGENT_RC_SKIP_DESKTOP:-0}}" = '1' ]; then
    echo 'Codex RC services started.'
    exit 0
fi

if [ "${CODEX_RC_OPEN_DESKTOP:-${AGENT_RC_OPEN_DESKTOP:-0}}" = '1' ]; then
    "$cli" app >/dev/null 2>&1 &
else
    echo 'Codex RC services started. Run codex app to open the desktop app, or set CODEX_RC_OPEN_DESKTOP=1.'
fi
