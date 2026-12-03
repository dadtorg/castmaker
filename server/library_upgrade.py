""""""
from __future__ import annotations

from typing import Any

def upgrade(host: Any) -> bool:
    """"""
    receipt, issue = host.module.store.read("rpg.json")
    if issue or not receipt or host.module.installed():
        return False
    host.module.install()
    return True
