#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTHONPATH="$PWD/python/src"
python -m unittest discover -s tests -v
npm --prefix typescript test
