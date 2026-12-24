#!/bin/bash
set -eu

# The upstream entrypoint keeps GOST alive after warp-svc dies. Exit so
# Docker restarts the whole container when the local daemon stops answering.
check_daemon() {
    sleep 30
    local failures=0
    while true; do
        if timeout --kill-after=2s 5s warp-cli --accept-tos status >/dev/null 2>&1; then
            failures=0
        else
            failures=$((failures + 1))
            if (( failures >= 3 )); then
                echo 'WARP daemon did not respond to three local checks, restarting container' >&2
                return 1
            fi
        fi
        sleep 5
    done
}

"$@" &
entrypoint=$!
check_daemon &
watchdog=$!
trap 'exit 0' TERM INT
trap 'kill "$entrypoint" "$watchdog" 2>/dev/null || true' EXIT
wait -n "$entrypoint" "$watchdog"
