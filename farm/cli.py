""""""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from farm import dropin

_TTY = sys.stdout.isatty()
DIM = "\033[2m" if _TTY else ""
BOLD = "\033[1m" if _TTY else ""
GREEN = "\033[32m" if _TTY else ""
AMBER = "\033[33m" if _TTY else ""
RED = "\033[31m" if _TTY else ""
OFF = "\033[0m" if _TTY else ""

def _source(value: str) -> str:
    """"""
    try:
        p = Path(value).expanduser()
        if p.is_file():
            return p.read_text(encoding="utf-8")
    except (OSError, ValueError):

        pass
    return value

def _describe(loaded: dropin.Loaded) -> None:
    """"""
    doc = loaded.doc
    kind = loaded.kind

    if kind == "recipe_pack":
        label = (doc.get("meta") or {}).get("label") or "a recipe pack"
        print(f"  {BOLD}{label}{OFF}")
        for r in doc.get("recipes", []):
            adapters = len(r.get("loras") or [])
            print(f"    · {r['label']}  {DIM}{r['steps']} steps, cfg {r['cfg']},"
                  f" {adapters} adapter(s){OFF}")
        models = doc.get("models") or []
        if models:
            total = sum(int(m.get("bytes") or 0) for m in models)
            size = f", {total / 1e9:.1f} GB to download" if total else ""
            print(f"    {len(models)} model file(s) to fetch{size}")
            notices = []
            for m in models:
                lic = m.get("licence") or {}
                if lic.get("attribution_required"):
                    notices.append("attribution required")
                if lic.get("hosted_service") == "forbidden":
                    notices.append("may not run on a paid generation service")
            for n in sorted(set(notices)):
                print(f"    {AMBER}licence: {n}{OFF}")

    elif kind == "cast_entry" and doc.get("type") == "actor":
        print(f"  {BOLD}an actor{OFF}  {DIM}({doc.get('subject_form')}){OFF}")
        if doc.get("identity_sentence"):
            print(f"    {doc['identity_sentence']}")
        if "apparent_age" in doc:
            print(f"    apparent age {doc['apparent_age']}")
        elif doc.get("subject_form") == "person":
            print(f"    {AMBER}no age set — cannot render until you set one{OFF}")
        else:

            print(f"    {DIM}no apparent age — not a person{OFF}")

    elif kind == "cast_entry" and doc.get("type") == "costume":
        print(f"  {BOLD}{doc.get('label') or 'a costume'}{OFF}")
        for p in doc.get("pieces", []):
            bits = " ".join(x for x in (p.get("colour"), p.get("garment")) if x)
            print(f"    · {bits}  {DIM}{p.get('material') or ''}{OFF}")

    elif kind == "story":
        label = (doc.get("meta") or {}).get("label") or "a story"
        print(f"  {BOLD}{label}{OFF}")
        print(f"    {len(doc.get('shots', []))} shot(s)")
        for role in doc.get("roles", []):
            hint = f"  {DIM}{role['hint']}{OFF}" if role.get("hint") else ""
            print(f"    {AMBER}role to fill:{OFF} {role['key']} "
                  f"({role['needs']}){hint}")

    elif kind in ("world", "studio"):

        label = (doc.get("name") or (doc.get("meta") or {}).get("label")
                 or f"a {kind}")
        print(f"  {BOLD}{label}{OFF}  {DIM}({kind}){OFF}")
        sections = [s for s in ("identity", "form", "grammar", "doctrine",
                                "ladder", "gates", "locale") if doc.get(s)]
        if sections:
            print(f"    carries {', '.join(sections)}")
        for field, noun in (("recipes", "recipe"), ("cast", "cast entry"),
                            ("models", "model file")):
            items = doc.get(field) or []
            if items:
                plural = "" if len(items) == 1 else "s"
                print(f"    {len(items)} {noun}{plural}")
        print(f"    {DIM}the library validates its inner shape on import{OFF}")

    else:
        print(f"  {BOLD}{kind or 'unknown'}{OFF}")

def _report(loaded: dropin.Loaded) -> None:
    if loaded.damaged:
        print(f"\n  {RED}This was damaged in transit.{OFF} Some fields may be wrong —")
        print("  copy the whole line again if anything below looks unexpected.")
    if not loaded.repairs:
        print(f"\n  {GREEN}Nothing needed fixing.{OFF}")
        return
    n = len(loaded.repairs)
    print(f"\n  {AMBER}{n} thing{'s' if n != 1 else ''} fixed{OFF} "
          f"{DIM}— nothing is refused, everything is reported{OFF}")
    for r in loaded.repairs:
        print(f"    {r}")

def _cmd_show(args) -> int:
    loaded = dropin.read(_source(args.source))
    if not loaded.usable:
        print(f"\n  {RED}Nothing readable in that.{OFF}")
        for r in loaded.repairs:
            print(f"    {r}")
        print()
        return 1
    print()
    _describe(loaded)
    _report(loaded)
    if args.json:
        print(f"\n{json.dumps(loaded.doc, indent=2)}")
    print()
    return 0

def _cmd_export(args) -> int:
    loaded = dropin.read(_source(args.source))
    if not loaded.usable:
        print(f"  {RED}Nothing readable in that.{OFF}", file=sys.stderr)
        return 1
    if loaded.repairs and not args.quiet:
        print(f"  {AMBER}{len(loaded.repairs)} thing(s) fixed before export{OFF} "
              f"{DIM}(run `pack show` to see them){OFF}", file=sys.stderr)
    print(dropin.write(loaded.doc))
    return 0

def _cmd_add(args) -> int:
    loaded = dropin.read(_source(args.source))
    if not loaded.usable:
        print(f"\n  {RED}Nothing readable in that.{OFF}")
        for r in loaded.repairs:
            print(f"    {r}")
        print()
        return 1

    print()
    _describe(loaded)
    _report(loaded)

    into = Path(args.into).expanduser()
    name = args.name or (loaded.doc.get("meta", {}) or {}).get("label") or loaded.kind
    slug = "".join(c if c.isalnum() or c in "-_" else "-" for c in str(name).lower())
    target = into / f"{slug.strip('-') or 'dropin'}.json"

    if not args.yes:
        print(f"\n  Would write {BOLD}{target}{OFF}")
        print(f"  {DIM}Nothing has been written. Pass --yes to apply.{OFF}\n")
        return 0

    into.mkdir(parents=True, exist_ok=True)
    if target.exists() and not args.replace:
        print(f"\n  {AMBER}{target.name} already exists.{OFF} "
              f"Pass --replace to overwrite it.\n")
        return 1
    target.write_text(json.dumps(loaded.doc, indent=2) + "\n", encoding="utf-8")
    print(f"\n  {GREEN}Added.{OFF} {target}\n")
    return 0

def main(argv: list[str] | None = None) -> int:

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")

    ap = argparse.ArgumentParser(prog="farm", description="Castmaker render farm.")
    sub = ap.add_subparsers(dest="group", required=True)

    pack = sub.add_parser("pack", help="drop-ins: recipes, actors, costumes, stories")
    psub = pack.add_subparsers(dest="cmd", required=True)

    show = psub.add_parser("show", help="what is in it, and what had to be fixed")
    show.add_argument("source", help="a .json file, or a scai1 line")
    show.add_argument("--json", action="store_true", help="also print the repaired document")
    show.set_defaults(fn=_cmd_show)

    exp = psub.add_parser("export", help="-> one pasteable scai1 line")
    exp.add_argument("source", help="a .json file, or a scai1 line")
    exp.add_argument("--quiet", action="store_true", help="do not mention repairs")
    exp.set_defaults(fn=_cmd_export)

    add = psub.add_parser("add", help="repair it and write it into your library")
    add.add_argument("source", help="a .json file, or a scai1 line")
    add.add_argument("--into", default=".", help="where to write it")
    add.add_argument("--name", default="", help="filename to use")
    add.add_argument("--yes", action="store_true", help="actually write it")
    add.add_argument("--replace", action="store_true", help="overwrite an existing file")
    add.set_defaults(fn=_cmd_add)

    args = ap.parse_args(argv)
    return int(args.fn(args))

if __name__ == "__main__":
    sys.exit(main())
