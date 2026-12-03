""""""
from __future__ import annotations

from dataclasses import dataclass, field

from farm.state.facts import Cost, Fact, Verdict, ordered, unmet_because
from farm.state.observe import Observation

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

HOURLY: dict[str, float] = {
    "rent_pod": 0.69,
    "stock_disk": 0.06,
    "create_volume": 0.0,       
}

MONTHLY: dict[str, float] = {
    "create_volume": 3.50,
}

BYTES_GB: dict[str, float] = {
    "stock_disk": 21.0,
    "install_deps": 0.3,
    "repair_toolchain": 0.1,
}

@dataclass
class Change:
    """"""

    fact: Fact
    
    state: Verdict
    
    needs: dict[str, Verdict] = field(default_factory=dict)

    auto: bool = False
    
    refusal: str = ""
    starts_hourly: float = 0.0
    starts_monthly: float = 0.0
    moves_gb: float = 0.0

    @property
    def id(self) -> str:
        return self.fact.action

    @property
    def blocked(self) -> bool:
        return bool(self.refusal)

    def line(self) -> str:
        head = f"{self.fact.id:<4} {self.fact.question}"
        if self.blocked:
            return f"  --  {head}\n        cannot yet: {self.refusal}"
        mark = "auto" if self.auto else "ASK "
        cost = ""
        if self.starts_hourly:
            cost = f"  [starts ${self.starts_hourly:.2f}/hr]"
        elif self.starts_monthly:
            cost = f"  [starts ${self.starts_monthly:.2f}/month]"
        elif self.moves_gb:
            cost = f"  [moves ~{self.moves_gb:.0f} GB]"
        return f"  {mark}  {head}{cost}"

@dataclass
class Plan:
    """"""

    seen: Observation
    changes: list[Change] = field(default_factory=list)

    satisfied: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        """"""
        return not self.changes and not self.unknown

    @property
    def starts_billing(self) -> float:
        return sum(one.starts_hourly for one in self.changes)

    @property
    def starts_monthly(self) -> float:
        return sum(one.starts_monthly for one in self.changes)

    @property
    def moves_gb(self) -> float:
        return sum(one.moves_gb for one in self.changes)

    def next_change(self) -> Change | None:
        """"""
        for one in self.changes:
            if not one.blocked:
                return one
        return None

    def runnable(self) -> tuple[Change, ...]:
        return tuple(one for one in self.changes if not one.blocked)

    def automatic(self) -> tuple[Change, ...]:
        return tuple(one for one in self.changes
                     if one.auto and not one.blocked)

    def by_fact(self, fact_id: str) -> Change | None:
        for one in self.changes:
            if one.fact.id == fact_id:
                return one
        return None

    def text(self) -> str:
        lines = ["", "  Castmaker -- what is left", ""]
        if self.complete:
            lines += ["  Nothing. Every fact this build requires is true.", ""]
            return "\n".join(lines)
        group = ""
        for one in self.changes:
            if one.fact.group != group:
                group = one.fact.group
                lines.append(f"  {group}")
            lines.append(one.line())
        lines += ["", "  ---"]
        lines.append(f"  would start billing   "
                     f"${self.starts_billing:.2f}/hr"
                     + (f" and ${self.starts_monthly:.2f}/month"
                        if self.starts_monthly else ""))
        lines.append(f"  would move            ~{self.moves_gb:.0f} GB")
        lines.append(f"  still unknown after   {len(self.unknown)} fact(s)"
                     + (f": {', '.join(self.unknown)}" if self.unknown else ""))

        if self.seen.verdict("M1") is TRUE and self.seen.pod_name:
            lines += ["",
                      f"  RUNNING NOW           {self.seen.pod_name} at "
                      f"${self.seen.pod_hourly:.2f}/hr"]
        for one in self.seen.elsewhere:
            lines.append(f"  ANOTHER COMPUTER      {one.get('name')} at "
                         f"${one.get('costPerHr') or 0}/hr -- not ours to end")
        lines.append("")
        return "\n".join(lines)

def from_observation(seen: Observation) -> Plan:
    """"""
    changes: list[Change] = []
    satisfied: list[str] = []
    unknown: list[str] = []

    for one in ordered():
        state = seen.verdict(one.id)
        if state is TRUE:
            satisfied.append(one.id)
            continue
        if state is UNKNOWN:
            unknown.append(one.id)

        if not one.action:
            continue
        changes.append(_change(one, state, seen))

    return Plan(seen=seen, changes=changes,
                satisfied=tuple(satisfied), unknown=tuple(unknown))

def _implemented() -> frozenset[str]:
    """"""
    try:
        from farm.state import apply

        return frozenset(apply.ACTIONS)
    except Exception:  # noqa: BLE001
        return frozenset()

def _pointless(action: str) -> str:
    """"""
    try:
        from farm.state import apply

        return apply.why_not(action)
    except Exception:  # noqa: BLE001
        return ""

def _change(one: Fact, state: Verdict, seen: Observation) -> Change:
    needs = {need: seen.verdict(need) for need in one.needs}
    refusal = unmet_because(one.id, seen.verdicts)
    if not refusal and one.action:
        refusal = _pointless(one.action)
    if not refusal and one.action and one.action not in _implemented():

        refusal = (
            f"this build has no way to do that yet, so there is nothing to "
            f"press. {seen.evidence(one.id) or one.because}")
    return Change(
        fact=one,
        state=state,
        needs=needs,
        auto=_automatic(one, state, needs, refusal),
        refusal=refusal,
        starts_hourly=HOURLY.get(one.action, 0.0),
        starts_monthly=MONTHLY.get(one.action, 0.0),
        moves_gb=BYTES_GB.get(one.action, 0.0),
    )

def _automatic(one: Fact, state: Verdict, needs: dict[str, Verdict],
               refusal: str) -> bool:
    """"""
    if refusal:
        return False

    if state is not FALSE:
        return False

    if any(held is not TRUE for held in needs.values()):
        return False
    
    if one.cost in (Cost.SPENDS, Cost.DESTROYS):
        return False

    if one.cost is Cost.BYTES:
        return False
    return True
