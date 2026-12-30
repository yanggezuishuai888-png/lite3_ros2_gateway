#!/usr/bin/env bash
set -eo pipefail
if [[ "${1:-}" == start ]]; then shift; fi
exec bash "$(dirname "$0")/../gateway.sh" dog "$@"
