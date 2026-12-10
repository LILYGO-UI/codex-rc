#!/bin/sh
# Bind Codex RC host services to the macOS Codex desktop app process.
set -eu

host_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
lifecycle=$host_dir/codex-session-hook.sh
state_dir=${CODEX_RC_HOOK_DIR:-${CODEX_HOME:-$HOME/.codex}/lilygo-ui-codex-rc-hook}
log_file=$state_dir/watcher.log
poll_seconds=${CODEX_RC_APP_POLL_SECONDS:-2}
app_process=${CODEX_RC_APP_PROCESS:-ChatGPT}

mkdir -p "$state_dir"
exec >>"$log_file" 2>&1

app_running() {
    if /usr/bin/pgrep -x "$app_process" >/dev/null 2>&1; then
        return 0
    fi

    if [ "$app_process" = 'ChatGPT' ] && [ -x /usr/bin/osascript ]; then
        result=$(/usr/bin/osascript -e 'tell application "ChatGPT" to get running' 2>/dev/null || true)
        [ "$result" = 'true' ]
        return
    fi

    return 1
}

running=0
stop_services() {
    if [ "$running" -eq 1 ]; then
        "$lifecycle" stop || true
        running=0
    fi
}

trap stop_services EXIT INT TERM

while :; do
    if app_running; then
        if [ "$running" -eq 0 ]; then
            if "$lifecycle" start; then
                running=1
            else
                printf '%s\n' 'Codex RC could not start. Retrying on the next check.' >&2
            fi
        fi
    else
        stop_services
    fi
    sleep "$poll_seconds"
done
