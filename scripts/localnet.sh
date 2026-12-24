#!/usr/bin/env bash
# A private Bittensor chain on this machine. Free, throwaway, and unreachable from outside.
#   scripts/localnet.sh start | stop | status
set -euo pipefail
NAME=regenesys_chain
# The devnet image as of 24 December 2026, pinned so every run uses the same chain.
IMAGE=ghcr.io/raofoundation/subtensor-localnet@sha256:0d7c5cb84ae9b6acf2f3cad9cf1e1fde06a320fcceda51f2521388494de178ea

block() {
  curl -s -m 2 --noproxy '*' -H 'content-type: application/json' \
    -d '{"id":1,"jsonrpc":"2.0","method":"chain_getHeader"}' http://127.0.0.1:9944 |
    sed -n 's/.*"number":"\(0x[0-9a-f]*\)".*/\1/p'
}

case "${1:-}" in
  start)
    if [ -z "$(docker ps -q -f "name=^$NAME$")" ]; then
      docker run -d --rm --name "$NAME" -p 127.0.0.1:9944:9944 "$IMAGE" >/dev/null
    fi
    # The node answers after about 25 seconds. Wait for a real block, not just an open port.
    for _ in $(seq 90); do
      n=$(block || true)
      if [ -n "$n" ] && [ $((n)) -gt 0 ]; then echo "Local chain is up at block $((n)), ws://127.0.0.1:9944"; exit 0; fi
      sleep 1
    done
    echo "The local chain didn't start. Its last lines:" >&2
    docker logs --tail 20 "$NAME" >&2 || true
    exit 1 ;;
  stop) docker stop "$NAME" >/dev/null 2>&1 && echo "Local chain stopped. Nothing is kept." || echo "It wasn't running." ;;
  status) n=$(block || true); [ -n "$n" ] && echo "Up at block $((n))" || { echo "Not running"; exit 1; } ;;
  *) echo "Usage: scripts/localnet.sh start | stop | status" >&2; exit 2 ;;
esac
