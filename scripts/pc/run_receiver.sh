#!/usr/bin/env bash
set -eo pipefail
exec bash "$(dirname "$0")/../gateway.sh" pc "$@"
