#!/bin/sh
# Show the current Codex RC pairing code in a dedicated terminal window.
set -eu

state_dir=${1:?missing Codex RC hook state directory}
active_file=$state_dir/active
if [ -n "${CODEX_RC_PAIR_BIN:-}" ]; then
    set -- "$CODEX_RC_PAIR_BIN"
else
    set -- "$HOME/.local/bin/codex-rc" pair
fi

if [ ! -x "$1" ]; then
    printf '%s\n' "Codex RC host command not found: $1" >&2
    exit 1
fi

printf '\033]0;Codex RC pairing code\007'
printf '%s\n\n' 'Codex RC pairing code'
"$@" code
printf '\n%s\n' 'This terminal window closes when the Codex session ends.'

while [ -f "$active_file" ]; do
    sleep 1
done
