#!/usr/bin/env bash
# SYNWAVE-SDK. Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTHONPATH="$PWD/python/src"
python tools/synwave_ci_validate.py
npm --prefix typescript ci
npm --prefix typescript run typecheck
python -m unittest discover -s tests -v
npm --prefix typescript test
