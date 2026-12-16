#!/bin/sh
set -eu
if [ "$(id -u)" = 0 ]; then
    mkdir -p "$DATA_DIR"
    chown clip:clip "$DATA_DIR"
    exec gosu clip "$@"
fi
exec "$@"
