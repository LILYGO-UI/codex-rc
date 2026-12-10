#!/bin/sh
# Start and stop the Codex RC host bridge around the Codex desktop app.
set -eu

host_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
state_dir=${CODEX_RC_HOOK_DIR:-${CODEX_HOME:-$HOME/.codex}/lilygo-ui-codex-rc-hook}
active_file=$state_dir/active
window_file=$state_dir/terminal-window-id
log_file=$state_dir/hook.log

mkdir -p "$state_dir"
exec >>"$log_file" 2>&1

quote_sh() {
    printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}

close_pair_terminal() {
    if [ ! -f "$window_file" ] || [ "$(uname -s 2>/dev/null || true)" != 'Darwin' ] || [ ! -x /usr/bin/osascript ]; then
        rm -f "$window_file"
        return 0
    fi

    window_id=$(cat "$window_file" 2>/dev/null || true)
    rm -f "$window_file"
    case "$window_id" in
        ''|*[!0-9]*) return 0 ;;
    esac

    /usr/bin/osascript -l JavaScript \
        -e "const terminal = Application('Terminal'); terminal.windows().forEach((window) => { if (window.id() === $window_id) window.close(); });" \
        >/dev/null 2>&1 || true
}

open_pair_terminal() {
    if [ "$(uname -s 2>/dev/null || true)" != 'Darwin' ] || [ ! -x /usr/bin/osascript ]; then
        printf '%s\n' 'The pairing window requires macOS Terminal. Run ~/.local/bin/codex-rc pair to get a code.'
        return 0
    fi

    command="$(quote_sh /bin/sh) $(quote_sh "$host_dir/codex-pair-terminal.sh") $(quote_sh "$state_dir")"
    jxa_command=$(printf '%s' "$command" | sed 's/\\/\\\\/g; s/"/\\"/g')
    window_id=$(/usr/bin/osascript -l JavaScript \
        -e "const terminal = Application('Terminal'); terminal.activate(); const tab = terminal.doScript(\"$jxa_command\"); tab.window().id();" \
        2>/dev/null || true)

    window_id=$(printf '%s' "$window_id" | tr -d '\r\n')
    case "$window_id" in
        ''|*[!0-9]*)
            printf '%s\n' 'Could not open Terminal. Run ~/.local/bin/codex-rc pair to get a code.'
            rm -f "$window_file"
            ;;
        *)
            printf '%s\n' "$window_id" >"$window_file"
            ;;
    esac
}

start_session() {
    close_pair_terminal
    rm -f "$active_file"

    /bin/sh "$host_dir/start-bridge.sh"
    : >"$active_file"
    open_pair_terminal
}

stop_session() {
    rm -f "$active_file"
    close_pair_terminal

    if [ -n "${CODEX_RC_PAIR_BIN:-}" ]; then
        set -- "$CODEX_RC_PAIR_BIN"
    else
        set -- "$HOME/.local/bin/codex-rc" pair
    fi
    if [ -x "$1" ]; then
        "$@" stop || true
    fi
}

case "${1:-}" in
    start)
        start_session
        ;;
    stop)
        stop_session
        ;;
    *)
        printf '%s\n' 'Usage: codex-session-hook.sh start|stop' >&2
        exit 2
        ;;
esac
