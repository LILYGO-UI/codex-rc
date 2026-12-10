#!/bin/sh
# Compatibility entry point. Use start.sh for new installations.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$src/start.sh" "$@"
