#!/bin/sh
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

case "$(uname -s 2>/dev/null || echo unknown)" in
    Darwin) exec "$src/start-macos.sh" "$@" ;;
    Linux) exec "$src/start-linux.sh" "$@" ;;
    MINGW*|MSYS*|CYGWIN*)
        if command -v powershell.exe >/dev/null 2>&1; then
            if command -v cygpath >/dev/null 2>&1; then
                script=$(cygpath -w "$src/start-windows.ps1")
            else
                script="$src/start-windows.ps1"
            fi
            exec powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"
        fi
        ;;
esac

echo 'No Codex RC startup script is available for this system. On Windows, use start-windows.ps1 or start-windows.bat.' >&2
exit 1
