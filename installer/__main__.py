""""""
from __future__ import annotations

import sys

from installer import checks, setup

def main(argv: list[str]) -> int:
    if not argv:
        return setup.main()
    if argv == ["check"]:
        return checks.main()
    print(
        f"\n  Unknown command: {' '.join(argv)}\n\n"
        "      python3 -m installer          set up this machine\n"
        "      python3 -m installer check    report on it, change nothing\n",
        file=sys.stderr,
    )
    return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
