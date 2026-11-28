#!/usr/bin/env bash
# The measurement is Python (phone_live.hairpin).  This name stays the CLI the
# runbook, the docs and the evidence directories use.
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/lib/python:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m tests.live.phone_live.hairpin "$@"
