#!/usr/bin/env bash
# The live repair run is Python (phone_live.doctor_fix).  This name stays the
# CLI the runbook, the docs and the change order use.
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/lib/python:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m tests.live.phone_live.doctor_fix "$@"
