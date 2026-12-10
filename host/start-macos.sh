#!/bin/sh
# Start Codex sharing and Codex RC on macOS.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
rc="$HOME/.local/bin/codex-rc"

if [ ! -x "$rc" ]; then
    sh "$src/install.sh"
fi

app=${CODEX_RC_CODEX_APP:-${AGENT_RC_CODEX_APP:-${1:-/Applications/ChatGPT.app}}}
if [ "$#" -eq 0 ] && [ ! -d "$app" ]; then
    app=/Applications/Codex.app
fi

cli=${CODEX_RC_CODEX_CLI:-${AGENT_RC_CODEX_CLI:-}}
exe=
if [ -z "$cli" ] && [ -d "$app" ]; then
    info="$app/Contents/Info.plist"
    if [ -f "$info" ]; then
        exe=$(/usr/libexec/PlistBuddy -c 'Print CFBundleExecutable' "$info")
        candidate="$app/Contents/Resources/codex-cli/bin/codex"
        if [ -x "$candidate" ]; then
            cli=$candidate
        fi
    fi
fi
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

if [ "${CODEX_RC_HEADLESS:-${AGENT_RC_HEADLESS:-0}}" != '1' ] && [ -n "$exe" ] && pgrep -x "$exe" >/dev/null 2>&1; then
    echo 'Quit the desktop app before starting Codex RC.' >&2
    exit 1
fi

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

if [ -d "$app" ] && [ -x /usr/bin/open ]; then
    exec /usr/bin/open --env CODEX_APP_SERVER_USE_LOCAL_DAEMON=1 -a "$app"
fi

"$cli" app
