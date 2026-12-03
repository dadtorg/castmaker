""""""
from __future__ import annotations

from pathlib import Path

CONNECTION_KEYS = {
    "COMFY_URL": "comfy_url", "COMFY_TOKEN": "comfy_token",
    "WRITER_API_KEY": "deepinfra_api_key", "WRITER_MODEL": "deepinfra_model",
}
SETUP_KEYS = frozenset({"RUNPOD_API_KEY", "CIVITAI_TOKEN", "HUGGINGFACE_TOKEN",
                        "COMFY_MODELS_DIR", "SETUP_CONFIG_HOST", "WRITER_URL"})
WRITER_URL = "https://openrouter.ai/api/v1"

WRITER_MODEL_DEFAULT = "deepseek/deepseek-v4.1-flash-1017"
FORMER_WRITER_MODEL_DEFAULTS = frozenset({"deepseek/deepseek-v4-flash"})

def legacy_values(data_root: Path) -> dict[str, str]:
    from server.readiness_store import ReadinessStore, StorageError
    value, issue = ReadinessStore(data_root).read("config.json")
    if issue:
        raise StorageError("Connection settings need repair. Restore their private file before continuing.")
    if value is None:
        return {}
    from server.readiness import validate_saved_configuration
    try:
        value = validate_saved_configuration(value)
    except (ValueError, TypeError, KeyError):
        raise StorageError("Connection settings are damaged. Restore them before continuing.") from None
    result = {key: value[field] for key, field in CONNECTION_KEYS.items()}
    result.update({key: "" for key in SETUP_KEYS})
    result.update(value.get("setup", {}))
    result["WRITER_URL"] = result.get("WRITER_URL") or (WRITER_URL if result["WRITER_API_KEY"] or result["WRITER_MODEL"] else "")
    if result["WRITER_API_KEY"] and not result["WRITER_MODEL"] and result["WRITER_URL"] == WRITER_URL:
        result["WRITER_MODEL"] = WRITER_MODEL_DEFAULT
    result["SETUP_RENDERER_MODE"] = {"runpod": "rented", "local": "local", "": ""}[value["renderer_mode"]]
    return result
