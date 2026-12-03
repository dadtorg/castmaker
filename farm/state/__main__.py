""""""
from __future__ import annotations

import sys

from installer import environment
from farm.state import apply as apply_, destroy as destroy_, facts, ledger, observe, plan

MARK = {facts.Verdict.TRUE: "yes", facts.Verdict.FALSE: "NO ",
        facts.Verdict.UNKNOWN: " ? "}

def _sweep(deep: bool = False):
    settings = environment.load()
    seen = observe.sweep(settings, deep=deep)
    ledger.observed(seen)
    return settings, seen

def show() -> int:
    """"""
    _, seen = _sweep()
    out = [""]
    group = ""
    for one in facts.ALL:
        if one.group != group:
            group = one.group
            out.append(f"  {group}")
        said = seen.evidence(one.id)
        out.append(f"   [{MARK[seen.verdict(one.id)]}] {one.id:<4} "
                   f"{one.question}")
        if said:
            out.append(f"           {said}")
    out += ["", "  ---"]
    unknown = seen.unknown_ids()
    out.append(f"  answered   {len(facts.ALL) - len(unknown)} of "
               f"{len(facts.ALL)}")
    if unknown:
        out.append(f"  not known  {', '.join(unknown)}")
    
    if seen.pod_name:
        out.append(f"  RUNNING    {seen.pod_name} at ${seen.pod_hourly:.2f}/hr")
    for one in seen.elsewhere:
        out.append(f"  ELSEWHERE  {one.get('name')} at "
                   f"${one.get('costPerHr') or 0}/hr -- another of your "
                   f"computers, not ours to end")
    out.append("")
    sys.stdout.write("\n".join(out))
    return 0 if seen.complete() else 1

def what_is_left() -> int:
    _, seen = _sweep()
    sys.stdout.write(plan.from_observation(seen).text())
    return 0

def repair() -> int:
    """"""
    settings, seen = _sweep()
    todo = plan.from_observation(seen)
    offered = todo.automatic()
    if not offered:
        sys.stdout.write("\n  Nothing to repair without being asked.\n"
                         "  `npm run state -- plan` says what is left.\n\n")
        return 0
    out = ["", "  Castmaker -- repairing", ""]
    ok = True
    for change in offered:
        try:
            held = apply_.one(todo, change.fact.id, settings)
        except apply_.Refused as why:
            out.append(f"  refused  {change.fact.id}  {why}")
            ok = False
            continue
        mark = "done    " if held.proved else "FAILED  "
        ok = ok and held.proved
        out.append(f"  {mark} {held.fact}  {held.said}")
        if held.ok and not held.proved:
            out.append("           it ran and the fact is still not true, so "
                       "this is reported as a failure rather than as done")
    out += ["", "  `npm run state` to see where that leaves things.", ""]
    sys.stdout.write("\n".join(out))
    return 0 if ok else 1

def destroy(argv: list[str]) -> int:
    word = argv[0] if argv else ""
    settings = environment.load()
    if "--disk" in argv:
        said = destroy_.disk(settings, confirm=word)
        sys.stdout.write(f"\n  {said}\n\n")
        return 0
    report = destroy_.machines(settings, confirm=word)
    sys.stdout.write(report.text())
    return 0 if not report.refused else 1

def where() -> int:
    """"""
    sys.stdout.write(f"\n  ledger  {ledger.path()}\n\n")
    for line in ledger.tail(20):
        sys.stdout.write(f"    {line[:200]}\n")
    sys.stdout.write("\n")
    return 0

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else "show"
    rest = argv[1:]
    if verb in ("show", "state", ""):
        return show()
    if verb == "plan":
        return what_is_left()
    if verb == "repair":
        return repair()
    if verb == "destroy":
        return destroy(rest)
    if verb == "ledger":
        return where()
    sys.stdout.write(
        "\n  Castmaker -- state\n\n"
        "      npm run state                 what is true right now\n"
        "      npm run state -- plan         what is left, and what it costs\n"
        "      npm run state -- repair       everything free and reversible\n"
        "      npm run state -- destroy end_machines\n"
        "      npm run state -- destroy delete_the_disk --disk\n"
        "      npm run state -- ledger       what has happened here\n\n")
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
