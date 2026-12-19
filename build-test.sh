#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTHONPATH="$PWD/python/src"
python tools/synwave_ci_validate.py
npm --prefix typescript ci
npm --prefix typescript run typecheck
python -m unittest discover -s tests -v
npm --prefix typescript test
