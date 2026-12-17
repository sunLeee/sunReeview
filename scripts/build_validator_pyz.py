"""Build the validator zipapp: ``python scripts/build_validator_pyz.py [OUT]``.

OUT defaults to ``tools/validate.pyz`` in the current folder. Copy the file into the
records repository (``sunreeview ops init-records-repo`` does it for a new repository).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sunreeview.validator.build import build_pyz  # noqa: E402


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else Path("tools/validate.pyz")
    print(build_pyz(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
