""""""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import types
import typing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "docs" / "src" / "content" / "docs" / "09-api"

PAGES: list[tuple[str, tuple[str, ...]]] = [
    ("outfits.md", ("/api/studio/cards/{card_id}/outfits", "/api/studio/outfits")),
    ("cards.md", ("/api/studio/cards", "/api/studio/looks")),
    ("scenes.md", ("/api/studio/scenes", "/api/studio/locations", "/api/studio/places")),
    ("images.md", ("/api/studio/images", "/api/studio/renders", "/api/studio/gallery",
                   "/api/studio/media", "/api/studio/exports", "/api/studio/dataset")),
    ("jobs.md", ("/api/studio/jobs",)),
    ("library.md", ("/api/studio/labels", "/api/studio/prompts", "/api/studio/keywords", "/api/studio/pod/loras",
                    "/api/studio/wardrobe", "/api/studio/dropins", "/api/studio/workshop")),
    ("operations.md", ("/api/studio/ops",)),
    ("worlds.md", ("/api/studio/meta", "/api/studio/writer-models", "/api/studio/status",
                   "/api/studio/themes", "/api/studio/render-defaults", "/api/studio/moderation",
                   "/api/themes", "/api/locale", "/api/modules", "/api/studio/restart")),
    ("setup.md", ("/api/setup", "/api/readiness", "/api/trace", "/api/dropins", "/api/health", "/api/doctor", "/api/studio/health",
                  "/api/support")),
]

SKIPPED = ("/docs", "/assets", "/media", "/")
START, END = "<!-- generated:api-reference:start -->", "<!-- generated:api-reference:end -->"

def build_app():
    """"""
    scratch = tempfile.mkdtemp(prefix="castmaker-api-docs-")
    os.environ["FARM_DATA"] = str(Path(scratch) / "data")
    sys.path.insert(0, str(ROOT))
    from server.app import create_app
    return create_app()

def page_for(path: str) -> str | None:
    if path == "/" or any(path == s or path.startswith(s + "/") for s in SKIPPED if s != "/"):
        return None
    for page, prefixes in PAGES:
        if any(path == p or path.startswith(p + "/") or path.startswith(p + "?") for p in prefixes):
            return page
    raise SystemExit(f"No API page owns {path}. Add its prefix to PAGES in {Path(__file__).name}.")

def type_name(annotation) -> str:
    """"""
    if annotation is None or annotation is type(None):
        return "null"
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        return " \\| ".join(type_name(a) for a in typing.get_args(annotation))
    if origin is typing.Literal:
        return " \\| ".join(repr(a).replace("'", '"') for a in typing.get_args(annotation))
    if origin is typing.Annotated:
        return type_name(typing.get_args(annotation)[0])
    if origin in (list, set, frozenset, tuple):
        args = typing.get_args(annotation)
        inner = ", ".join(type_name(a) for a in args if a is not Ellipsis) if args else "any"
        return f"{origin.__name__}[{inner}]"
    if origin is dict:
        args = typing.get_args(annotation)
        return f"dict[{', '.join(type_name(a) for a in args)}]" if args else "object"
    if isinstance(annotation, type):
        return {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
                "dict": "object", "list": "list"}.get(annotation.__name__, annotation.__name__)
    return str(annotation).replace("typing.", "")

def constraints(field) -> str:
    """"""
    said = []
    for item in getattr(field, "metadata", []) or []:
        for attribute, label in (("min_length", "min length"), ("max_length", "max length"),
                                 ("ge", "≥"), ("gt", ">"), ("le", "≤"), ("lt", "<")):
            value = getattr(item, attribute, None)
            if value is not None:
                said.append(f"{label} {value}" if " " in label else f"{label}{value}")
    return ", ".join(said)

def json_default(value) -> str:
    """"""
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)

def model_rows(model) -> list[str]:
    rows = []
    for name, field in model.model_fields.items():
        required = "yes" if field.is_required() else "no"
        default = "" if field.is_required() else json_default(field.get_default(call_default_factory=True))
        default = default.replace("|", "\\|")
        if len(default) > 40:
            default = default[:37] + "…"
        bounds = constraints(field)
        rows.append(f"| `{name}` | {type_name(field.annotation)} | {required} | "
                    f"{('`' + default + '`') if default else ''} | {bounds} |")
    return rows

def body_model(route):
    field = getattr(route, "body_field", None)
    if field is None:
        return None
    annotation = getattr(getattr(field, "field_info", None), "annotation", None)
    if isinstance(annotation, type) and hasattr(annotation, "model_fields"):
        return annotation
    return None

def render(routes) -> dict[str, str]:
    by_page: dict[str, list] = {}
    for route in routes:
        page = page_for(route.path)
        if page is not None:
            by_page.setdefault(page, []).append(route)
    out = {}
    for page, _ in PAGES:
        rows, models, seen = [], [], set()
        for route in sorted(by_page.get(page, []), key=lambda r: (r.path, sorted(r.methods))):
            model = body_model(route)
            query = [p.name for p in route.dependant.query_params]
            status = route.status_code or 200
            for method in sorted(route.methods - {"HEAD"}):
                rows.append(f"| {method} | `{route.path}` | `{route.name}` | "
                            f"{('`' + model.__name__ + '`') if model else ''} | "
                            f"{', '.join('`' + q + '`' for q in query)} | {status} |")
            if model is not None and model.__name__ not in seen:
                seen.add(model.__name__)
                models.append((model.__name__, model_rows(model)))
        lines = [START, "", "| Method | Path | Handler | Request body | Query | Success |",
                 "|---|---|---|---|---|---|", *rows, ""]
        for name, fields in sorted(models):
            lines += [f"### {name}", "", "| Field | Type | Required | Default | Bounds |",
                      "|---|---|---|---|---|", *fields, ""]
        lines.append(END)
        out[page] = "\n".join(lines)
    return out

def apply(tables: dict[str, str], check: bool) -> int:
    stale = []
    for page, table in tables.items():
        path = API / page
        text = path.read_text(encoding="utf-8")
        pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
        if not pattern.search(text):
            raise SystemExit(f"{path.relative_to(ROOT)} has no generated markers; add {START} and {END}.")
        updated = pattern.sub(lambda _: table, text, count=1)
        if updated != text:
            stale.append(path.relative_to(ROOT).as_posix())
            if not check:
                path.write_text(updated, encoding="utf-8")
    if check and stale:
        print("Stale API reference tables: " + ", ".join(stale) + ". Run python tools/docs_api/generate.py.")
        return 1
    print(("Checked " if check else "Wrote ") + f"{len(tables)} API reference pages"
          + (f"; updated {', '.join(stale)}." if stale and not check else "."))
    return 0

def main() -> int:
    parser = argparse.ArgumentParser(description='Write the API reference tables from the routes the server declares.')
    parser.add_argument("--check", action="store_true", help="fail when a generated table is stale")
    args = parser.parse_args()
    from fastapi.routing import APIRoute
    app = build_app()
    routes = [r for r in app.routes if isinstance(r, APIRoute)]
    return apply(render(routes), args.check)

if __name__ == "__main__":
    raise SystemExit(main())
