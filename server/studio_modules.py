""""""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from server import studio_schema

_LORA_NODE = "LoraLoaderModelOnly"
INSTALLED_REMEMBERED_S = 10.0

class ModuleError(ValueError):
    pass

class MachineStopped(ModuleError):
    pass

class RendererStarting(ModuleError):
    pass

def _join(names: list[str]) -> str:
    """"""
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]

class RPGModule:
    def __init__(self, readiness: Any, package_root: Path,
                 validate_package: Callable[[], None]) -> None:
        self.readiness = readiness
        self.store = readiness.store
        self.package_root = package_root
        self.validate_package = validate_package
        self.catalog = self.store.data_root / "studio" / "catalog.db"
        self._installed_lock = threading.Lock()
        self._installed_until = 0.0
        self._digest_lock = threading.Lock()
        self._digest_until = 0.0
        self._digest_value = ""

    def digest(self) -> str:
        required = {"genre.json", "recipes.json", "install.json", "requirements.json"}
        if self.package_root.is_symlink() or not self.package_root.is_dir():
            raise ModuleError("The RPG package is missing. Run setup to repair the application files.")
        digest = hashlib.sha256()
        found: set[str] = set()
        for path in sorted(self.package_root.rglob("*")):
            if path.is_symlink():
                raise ModuleError("RPG contains an unsupported file link. Run setup to restore the package.")
            if not path.is_file():
                continue
            name = path.relative_to(self.package_root).as_posix()
            if path.stat().st_size > 4_000_000:
                raise ModuleError("An RPG package file is too large. Run setup to restore the package.")
            found.add(name)
            digest.update(name.encode("utf-8") + b"\0" + hashlib.sha256(path.read_bytes()).digest())
        if not required <= found:
            raise ModuleError("The RPG package is incomplete. Run setup to repair the application files.")
        return digest.hexdigest()

    def installed(self) -> bool:
        if self.catalog.parent.is_symlink():
            return False
        receipt, issue = self.store.read("rpg.json")
        if issue or not receipt or receipt.get("schema") != 1:
            return False
        try:
            if receipt.get("digest") != self.digest():
                return False
            studio_schema.verify(self.catalog)
            return True
        except (ModuleError, studio_schema.CatalogError, OSError):
            return False

    def recent_digest(self) -> str:
        """"""
        with self._digest_lock:
            if time.monotonic() >= self._digest_until:
                self._digest_value = self.digest()
                self._digest_until = time.monotonic() + INSTALLED_REMEMBERED_S
            return self._digest_value

    def recently_installed(self) -> bool:
        """"""
        with self._installed_lock:
            if time.monotonic() < self._installed_until:
                return True
            if not self.installed():
                self._installed_until = 0.0
                return False
            self._installed_until = time.monotonic() + INSTALLED_REMEMBERED_S
            return True

    def install(self) -> None:
        with self._installed_lock:
            self._installed_until = 0.0
        with self._digest_lock:
            self._digest_until = 0.0
        with self.store.transaction():
            if self.catalog.parent.is_symlink():
                raise ModuleError("Studio storage must be a regular folder. Your existing files are kept.")
            digest = self.digest()
            self.validate_package()
            studio_schema.install(self.catalog)
            if digest != self.digest():
                raise ModuleError("RPG changed during installation. Retry to finish with the current package.")
            _, issue = self.store.read("rpg.json")
            self.store.write("rpg.json", {"schema": 1, "digest": digest,
                "catalog_version": studio_schema.VERSION}, preserve=bool(issue))

    def _seed_only_files(self) -> frozenset[str]:
        """"""
        try:
            manifest = json.loads((self.package_root / "install.json").read_text(encoding="utf-8"))
            files = manifest.get("files", [])
        except (OSError, ValueError):
            return frozenset()
        if not isinstance(files, list):
            return frozenset()
        return frozenset(Path(str(entry["path"])).name for entry in files
                          if isinstance(entry, dict) and entry.get("seed") and not entry.get("url")
                          and not entry.get("mirrors") and isinstance(entry.get("path"), str))

    def renderer_inventory(self, nodes: dict[str, Any]) -> dict[str, Any]:
        """"""
        requirements = json.loads((self.package_root / "requirements.json").read_text(encoding="utf-8"))
        required_nodes = requirements["nodes"]
        required_models = requirements["models"]
        if (not isinstance(required_nodes, list) or not required_nodes
                or not all(isinstance(name, str) for name in required_nodes)
                or not isinstance(required_models, dict) or not required_models):
            raise ModuleError("The RPG renderer requirements need repair.")
        missing_nodes = [name for name in required_nodes if name not in nodes]

        def choices(node_name: str, input_name: str) -> list[str]:
            definition = nodes.get(node_name, {}).get("input", {})
            declared = {**definition.get("optional", {}), **definition.get("required", {})}
            value = declared.get(input_name)
            options = value[0] if isinstance(value, list) and value and isinstance(value[0], list) else []
            if isinstance(value, list) and len(value) > 1 and value[0] == "COMBO" and isinstance(value[1], dict):
                options = value[1].get("options", [])
            return options

        missing_models = []
        for node_name, inputs in required_models.items():
            if node_name == _LORA_NODE:
                continue
            if not isinstance(inputs, dict):
                raise ModuleError("The RPG model requirements need repair.")
            for input_name, filenames in inputs.items():
                if not isinstance(filenames, list) or not all(isinstance(name, str) for name in filenames):
                    raise ModuleError("The RPG model requirements need repair.")
                missing_models.extend(name for name in filenames if name not in choices(node_name, input_name))
        missing_models = sorted(set(missing_models))

        lora_inputs = required_models.get(_LORA_NODE)
        if lora_inputs is None:

            ready = not missing_nodes and not missing_models
            return {"digest": self.digest(), "status": "ready" if ready else "needs_attention",
                    "message": ("RPG's required rendering nodes and models are available." if ready else
                                "Your renderer needs RPG components: " + ", ".join(missing_nodes + missing_models) + ". Install them in ComfyUI and reconnect."),
                    "missing_nodes": missing_nodes, "missing_models": missing_models,
                    "available_recipes": [], "unavailable_recipes": {}}
        if not isinstance(lora_inputs, dict) or "lora_name" not in lora_inputs:
            raise ModuleError("The RPG model requirements need repair.")
        lora_choices = set(choices(_LORA_NODE, "lora_name"))

        try:
            bank = json.loads((self.package_root / "recipes.json").read_text(encoding="utf-8"))
            recipes = bank["recipes"]
            if not isinstance(recipes, list) or not recipes:
                raise ValueError
        except (OSError, ValueError, KeyError):
            raise ModuleError("The RPG recipe list needs repair.") from None

        seed_only = self._seed_only_files()
        available_recipes: list[str] = []
        unavailable_recipes: dict[str, list[str]] = {}
        for recipe in recipes:
            if not isinstance(recipe, dict) or not recipe.get("enabled") or not recipe.get("id"):
                continue
            recipe_id = str(recipe["id"])
            names = [item[0] if isinstance(item, list) and item else item for item in recipe.get("loras") or []]
            missing = [name for name in names if isinstance(name, str) and name and name not in lora_choices]
            if missing:
                unavailable_recipes[recipe_id] = missing
            else:
                available_recipes.append(recipe_id)

        ready = not missing_nodes and not missing_models and bool(available_recipes)
        if missing_nodes or missing_models:
            message = ("Your renderer needs RPG components: " + ", ".join(missing_nodes + missing_models)
                       + ". Install them in ComfyUI and reconnect.")
        elif not available_recipes:
            message = ("None of RPG's styles can render on this renderer yet. " + self._describe_unavailable(unavailable_recipes, seed_only)
                       if unavailable_recipes else "None of RPG's styles are enabled.")
        else:
            message = "RPG's required rendering nodes and models are available."
            if unavailable_recipes:
                message += " " + self._describe_unavailable(unavailable_recipes, seed_only)
        return {"digest": self.digest(), "status": "ready" if ready else "needs_attention",
                "message": message, "missing_nodes": missing_nodes, "missing_models": missing_models,
                "available_recipes": available_recipes, "unavailable_recipes": unavailable_recipes}

    @staticmethod
    def _describe_unavailable(unavailable: dict[str, list[str]], seed_only: frozenset[str]) -> str:
        """"""
        groups: list[tuple[tuple[str, ...], list[str]]] = []
        for recipe_id, missing in unavailable.items():
            key = tuple(missing)
            for group_key, ids in groups:
                if group_key == key:
                    ids.append(recipe_id)
                    break
            else:
                groups.append((key, [recipe_id]))
        sentences = []
        for missing, ids in groups:
            verb = "needs" if len(ids) == 1 else "need"
            clause = f"{_join(ids)} {verb} {_join(list(missing))}"
            if missing and all(name in seed_only for name in missing):
                ships = "ships" if len(missing) == 1 else "ship"
                clause += f", which {ships} only with the rented renderer"
            sentences.append(clause + ".")
        return " ".join(sentences)

    def probe(self, *, remembered: bool = False) -> dict[str, Any]:
        result = {"id": "rpg", "status": "unconfigured", "code": "rpg_install_required",
                  "message": "Install RPG to prepare your characters, wardrobe, and scenes.", "installed": False}
        if not (self.recently_installed() if remembered else self.installed()):
            receipt, issue = self.store.read("rpg.json")
            if receipt or issue:
                result.update(status="needs_attention", code="rpg_repair_required",
                              message="RPG needs repair after an update or interrupted installation. Your Studio work is kept.")
            return result
        result["installed"] = True
        config, config_issue = self.readiness._config()
        state, state_issue = self.readiness._state(config)
        renderer = state["components"]["renderer"]
        proof = renderer.get("rpg", {})
        if (config_issue or state_issue or state["config_revision"] != config["revision"]
                or renderer.get("session_id") != self.readiness.session_id
                or renderer.get("expires_at", 0) <= self.readiness.clock()
                or renderer.get("status") != "ready"
                or proof.get("digest") != (self.recent_digest() if remembered else self.digest())):
            return {**result, "status": "needs_attention", "code": "rpg_reconnect_required",
                    "message": "RPG is installed. Reconnect rendering to check that its models are available."}
        result["available_recipes"] = proof.get("available_recipes", [])
        result["unavailable_recipes"] = proof.get("unavailable_recipes", {})
        if proof.get("status") != "ready":
            return {**result, "status": "needs_attention", "code": "rpg_components_missing",
                    "message": str(proof.get("message", "RPG is installed. Reconnect to verify its renderer."))}
        return {**result, "status": "ready", "code": "rpg_ready",
                "message": str(proof.get("message") or
                               "RPG is installed and its renderer components are available. Your Studio is ready to open.")}
