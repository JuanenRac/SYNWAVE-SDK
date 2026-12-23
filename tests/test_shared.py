# =============================================================================
# SYNWAVE - tests/test_shared.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# The lists of states, codes and permissions are the generated files of SYNWAVE-CORE, copied as they are.
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python" / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import sync_contracts  # noqa: E402
from synwave_sdk import shared  # noqa: E402

CORE = Path(os.environ.get("SYNWAVE_CORE_DIR") or ROOT.parent / "SYNWAVE-CORE")
ENUMS = [value for value in vars(shared).values()
         if isinstance(value, type) and issubclass(value, shared.StrEnum) and value is not shared.StrEnum]

# A text, and the literals that list texts: an array, a set or a tuple, or a union of types.
TEXT = re.compile("[\"']([^\"'\\n]*)[\"']")
LITERALS = re.compile("[\\[{(]\\s*[\"'][^\\[\\]{}()]*[\\]})]|(?:\"[^\"\\n]*\"\\s*\\|\\s*)+\"[^\"\\n]*\"")


class SharedListsTest(unittest.TestCase):
    def test_the_copies_were_not_edited_here(self):
        self.assertEqual(sync_contracts.edited(), [])

    def test_the_copies_are_those_of_core(self):
        if not (CORE / "schemas" / "generated").is_dir():
            self.skipTest("SYNWAVE-CORE with its generated lists is not next to this repository; comparison skipped")
        for name, target in sync_contracts.CODE.items():
            self.assertEqual(sync_contracts.text_of(ROOT / target),
                             sync_contracts.text_of(CORE / "schemas" / "generated" / name), target)

    def test_no_source_writes_a_list_of_its_own(self):
        self.assertTrue(ENUMS)
        sources = [*(ROOT / "python" / "src").rglob("*.py"), *(ROOT / "typescript" / "src").rglob("*.ts")]
        for path in sources:
            if path.name in ("shared.py", "shared.ts"):
                continue
            text = path.read_text(encoding="utf-8")
            # Every literal that lists texts: an array, a set, a tuple or a union of types.
            literals = LITERALS.findall(text)
            for literal in literals:
                values = set(TEXT.findall(literal))
                for enum in ENUMS:
                    wanted = {member.value for member in enum}
                    self.assertFalse(wanted <= values, f"{path.name} writes its own copy of {enum.__name__}")


if __name__ == "__main__":
    unittest.main()
