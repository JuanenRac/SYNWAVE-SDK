#!/usr/bin/env python3
# =============================================================================
# SYNWAVE - tools/sync_contracts.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Keeps the lists of states, codes and permissions equal to those of SYNWAVE-CORE, which writes them as code.

    python tools/sync_contracts.py            # copies them from SYNWAVE-CORE, next to this repository
    python tools/sync_contracts.py --check    # exit 1 when a copy differs from SYNWAVE-CORE
    python tools/sync_contracts.py --verify   # exit 1 when a copy was edited here (needs no SYNWAVE-CORE)

Edit a list in SYNWAVE-CORE, never in the copy. tools/contracts/SOURCE.json records the digest of each copy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "tools" / "contracts" / "SOURCE.json"
# File of schemas/generated/ in SYNWAVE-CORE -> where its copy sits here.
CODE = {"shared.py": "python/src/synwave_sdk/shared.py", "shared.ts": "typescript/src/shared.ts"}


def text_of(path: Path) -> str | None:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n") if path.is_file() else None


def digest(text: str | None) -> str | None:
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


def edited() -> list[str]:
    """The copies that differ from the record."""
    recorded = json.loads(RECORD.read_text(encoding="utf-8"))["sha256"]
    return sorted(target for name, target in CODE.items() if recorded.get(name) != digest(text_of(ROOT / target)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true")
    group.add_argument("--verify", action="store_true")
    parser.add_argument("--core", type=Path, default=ROOT.parent / "SYNWAVE-CORE")
    options = parser.parse_args()

    if options.verify:
        differs = edited()
    else:
        wanted = {name: text_of(options.core / "schemas" / "generated" / name) for name in CODE}
        missing = [name for name, text in wanted.items() if text is None]
        if missing:
            print(f"CONTRACTS=FAIL no {', '.join(missing)} in {options.core}", file=sys.stderr)
            return 1
        differs = sorted(target for name, target in CODE.items() if wanted[name] != text_of(ROOT / target))
        if not options.check:
            for name, target in CODE.items():
                (ROOT / target).write_text(wanted[name], encoding="utf-8", newline="\n")
            RECORD.parent.mkdir(parents=True, exist_ok=True)
            record = {"source": "SYNWAVE-CORE", "sha256": {name: digest(text) for name, text in wanted.items()}}
            RECORD.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"CONTRACTS=PASS copied={len(differs)}")
            return 0

    if differs:
        print(f"CONTRACTS=FAIL differs: {', '.join(differs)}", file=sys.stderr)
        return 1
    print(f"CONTRACTS=PASS files={len(CODE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
