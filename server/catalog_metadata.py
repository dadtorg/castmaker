""""""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter

def metadata(host: Any, locale: str = "en") -> dict[str, Any]:
    from engine.core import genres, i18n, pack_authoring, recipe_bank
    from engine.core.services import dataset, intensity
    from engine.core.services.jobs import LANE_LIMITS, RENDER_LANE_OWNER

    from engine.core.db import connect_read
    from engine.core.services import render_default

    categories = genres.registry(locale)
    activation = genres.activation_status()
    chosen = {identifier: "" for identifier in categories}
    minted: list[dict[str, Any]] = []
    try:
        connection = connect_read()
    except (OSError, sqlite3.Error):
        connection = None
    if connection is not None:
        try:
            chosen = {identifier: render_default.chosen(connection, identifier) for identifier in categories}
            from engine.core.services import minted_recipes
            minted = minted_recipes.picker_items(connection)
        except sqlite3.Error:
            pass
        finally:
            connection.close()
    for identifier, category in categories.items():
        lines = genres.served_brief_lines(identifier)
        if lines:
            category["brief_lines"] = lines
        versions = genres.set_versions(identifier)
        if versions:
            category["set_versions"] = [{"key": key, "label": i18n.resolve(kind["label"], locale, identifier)}
                                        for key, kind in versions.items()]
        casting = category.get("casting")
        if isinstance(casting, dict):
            category["casting"] = genres.casting_served(casting, identifier)
        own_minted = [row["id"] for row in minted if row.get("genre") == identifier]
        if own_minted and isinstance(category.get("recipes"), list):
            category["recipes"] = [*category["recipes"], *own_minted]
        category["ladder_words"] = genres.ladder_words(identifier, locale)
        category["dataset"] = dataset.served(identifier, locale)
        category["pack_default_recipe"] = genres.default_recipe(identifier, "scene")
        if chosen[identifier]:
            category["default_recipe_by_kind"] = {kind: chosen[identifier] for kind in genres.RECIPE_KINDS}
        authoring = genres.authoring(identifier)
        capabilities = genres.capabilities(identifier)
        capabilities["local_draft"] = bool(category.get("has_local_draft") and authoring.get("local_draft"))
        category.update(
            package_identity=genres.package_identity(identifier), capabilities=capabilities,
            subject_class=genres.subject_class(identifier),
            condition_required=genres.condition_required(identifier),
            attributes={"schema_version": 1, **{
                kind: genres.attribute_schema(identifier, kind) for kind in ("card", "outfit", "scene")
            }}, authoring=authoring, activation=activation.get(identifier),
        )
    snapshot = host.readiness.snapshot()
    model = snapshot["configuration"]["deepinfra_model"]
    return {
        "locale": locale, "dir": i18n.direction(locale), "locales": i18n.available(),
        "strings": i18n.strings(locale), "categories": categories,
        "package_activation": {"consumer": "api", "packages": activation},
        "authoring_profile": pack_authoring.profile_identity(),
        "lanes": dict(LANE_LIMITS), "render_lane_owner": RENDER_LANE_OWNER,
        "providers": {"writer": f"local:{model}" if model else "OpenRouter", "renderer": "comfy"},
        "recipes": _with_minted(recipe_bank.listing(), minted),
        "intensity_rungs": {identifier: intensity.listing(identifier) for identifier in categories},
        "crop_face_states": intensity.CROP_FACE_STATE,
    }

def _with_minted(listing: dict[str, Any], minted: list[dict[str, Any]]) -> dict[str, Any]:
    if not minted:
        return listing
    return {**listing, "items": [*(listing.get("items") or []), *minted]}

def writer_models(host: Any) -> dict[str, Any]:
    snapshot = host.readiness.snapshot()
    configuration = snapshot["configuration"]
    configured = configuration["deepinfra_model"]
    observed = set(snapshot["available_models"])
    writer = next(component for component in snapshot["components"] if component["id"] == "writer")
    connected = writer["status"] == "ready" and configuration["deepinfra_api_key_set"]
    choices = sorted(observed | ({configured} if configured else set()))
    items = []
    for model in choices:
        runnable = bool(connected and model in observed)
        items.append({"id": f"local:{model}", "provider": "local", "model": model,
                      "runnable": runnable, "production": model == configured,
                      "why": "" if runnable else "Reconnect OpenRouter in setup to verify this prompt model."})
    return {"items": items, "hint": "Model choices reflect the latest connection check. Reconnect in setup to refresh them."}

def router(host: Any) -> APIRouter:
    result = APIRouter()

    @result.get("/api/studio/meta")
    def read_metadata(locale: str = "en") -> dict[str, Any]:
        return metadata(host, locale)

    @result.get("/api/studio/writer-models")
    def read_writer_models() -> dict[str, Any]:
        return writer_models(host)

    return result
