"""Using the operator's own ComfyUI (installer/local_comfy/adopt.py, server/local_comfy.py).

The object_info fixture was read from a real ComfyUI v0.33.1 (CPU, empty
placeholder weights) after Castmaker had added KJNodes and the model files, so
the release's RPG workflows pass ComfyUI's own check against it.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from installer.local_comfy import adopt

ROOT = Path(__file__).resolve().parents[2]
INFO = json.loads((ROOT / "tests/fixtures/local_comfy_object_info.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def lock():
    return adopt.load_lock(None)


def _survey(tmp_path: Path, *, info=None, version="0.33.1", local=True, devices=None) -> dict:
    models = tmp_path / "ComfyUI" / "models"
    nodes = tmp_path / "ComfyUI" / "custom_nodes"
    for folder in ("diffusion_models", "text_encoders", "vae", "loras", "checkpoints"):
        (models / folder).mkdir(parents=True, exist_ok=True)
    nodes.mkdir(parents=True, exist_ok=True)
    folders = {folder: [str(models / folder)] for folder in ("diffusion_models", "text_encoders", "vae", "loras", "checkpoints")}
    folders["custom_nodes"] = [str(nodes)]
    return {"url": "http://127.0.0.1:8188" if local else "http://comfy.example.net:8188", "local": local,
            "version": version, "os": "linux", "python_version": "3.12.0", "embedded_python": False, "argv": ["main.py"],
            "devices": devices if devices is not None else [{"name": "cuda:0 NVIDIA GeForce RTX 4090", "type": "cuda", "vram_gb": 25.4}],
            "info": copy.deepcopy(INFO if info is None else info), "folders": folders}


def _without_lora(info: dict, name: str) -> dict:
    info = copy.deepcopy(info)
    names = info["LoraLoaderModelOnly"]["input"]["required"]["lora_name"][0]
    names.remove(name)
    return info


def test_a_complete_comfyui_is_ready_for_every_theme(tmp_path, lock):
    evaluation = adopt.evaluate(_survey(tmp_path), lock)
    assert evaluation["ready"], evaluation
    assert evaluation["missing_files"] == [] and evaluation["missing_packs"] == []
    assert adopt.plan(_survey(tmp_path), evaluation)["steps"] == []


def test_a_missing_node_names_the_pack_the_rented_image_pins(tmp_path, lock):
    info = copy.deepcopy(INFO)
    del info["Krea2PromptWeight"]
    found = _survey(tmp_path, info=info)
    evaluation = adopt.evaluate(found, lock)
    assert not evaluation["ready"]
    assert evaluation["missing_packs"] == ["ComfyUI-KJNodes"]
    step = next(s for s in adopt.plan(found, evaluation)["steps"] if s["kind"] == "node")
    assert step["state"] == "install"
    assert step["url"].endswith("/archive/3f20054214fec9f9234fd3841ae6f1e4287948f6.tar.gz")
    assert step["target"] == str(tmp_path / "ComfyUI" / "custom_nodes" / "ComfyUI-KJNodes")


def test_a_pack_already_in_the_folder_but_not_loaded_asks_for_a_restart(tmp_path, lock):
    info = copy.deepcopy(INFO)
    del info["Krea2PromptWeight"]
    found = _survey(tmp_path, info=info)
    (tmp_path / "ComfyUI" / "custom_nodes" / "ComfyUI-KJNodes").mkdir()
    the_plan = adopt.plan(found, adopt.evaluate(found, lock))
    assert [s["state"] for s in the_plan["steps"] if s["kind"] == "node"] == ["present"]
    assert the_plan["restart"]


def test_a_missing_file_downloads_into_the_folder_comfyui_reads(tmp_path, lock):
    found = _survey(tmp_path, info=_without_lora(INFO, "rpg-v7.safetensors"))
    evaluation = adopt.evaluate(found, lock)
    assert [m["path"] for m in evaluation["missing_files"]] == ["loras/rpg-v7.safetensors"]
    the_plan = adopt.plan(found, evaluation)
    assert the_plan["refused"] == []
    assert the_plan["steps"] == [{"kind": "model", "path": "loras/rpg-v7.safetensors", "bytes": 228587304,
                                  "target": str(tmp_path / "ComfyUI/models/loras/rpg-v7.safetensors"),
                                  "state": "download"}]


def test_a_file_of_the_same_name_with_other_bytes_is_never_replaced(tmp_path, lock):
    found = _survey(tmp_path, info=_without_lora(INFO, "rpg-v7.safetensors"))
    theirs = tmp_path / "ComfyUI/models/loras/rpg-v7.safetensors"
    theirs.write_bytes(b"the operator's own file")
    the_plan = adopt.plan(found, adopt.evaluate(found, lock))
    assert the_plan["steps"][0]["state"] == "conflict"
    assert any("never replaces your files" in line for line in the_plan["refused"])
    with pytest.raises(adopt.AdoptError):
        adopt.apply(found, adopt.evaluate(found, lock), the_plan, data_root=tmp_path / "data", credentials={})
    assert theirs.read_bytes() == b"the operator's own file"


def test_the_same_file_already_on_disk_is_reused(tmp_path, lock, monkeypatch):
    found = _survey(tmp_path, info=_without_lora(INFO, "rpg-v7.safetensors"))
    theirs = tmp_path / "ComfyUI/models/loras/rpg-v7.safetensors"
    entry = next(e for e in adopt.evaluate(found, lock)["missing_files"] if e["path"] == "loras/rpg-v7.safetensors")
    with theirs.open("wb") as stream:
        stream.truncate(entry["bytes"])   # sparse: the right size without writing it
    monkeypatch.setattr(adopt, "file_sha256", lambda path: entry["sha256"])
    the_plan = adopt.plan(found, adopt.evaluate(found, lock))
    assert the_plan["steps"][0]["state"] == "present"
    assert the_plan["refused"] == []


def test_a_folder_comfyui_does_not_read_is_refused(tmp_path, lock):
    found = _survey(tmp_path, info=_without_lora(INFO, "rpg-v7.safetensors"))
    the_plan = adopt.plan(found, adopt.evaluate(found, lock), models_override=str(tmp_path / "elsewhere"))
    assert any("does not read loras files" in line for line in the_plan["refused"])


def test_a_comfyui_on_another_computer_gets_steps_never_writes(tmp_path, lock):
    info = copy.deepcopy(INFO)
    del info["Krea2PromptWeight"]
    found = _survey(tmp_path, info=_without_lora(info, "rpg-v7.safetensors"), local=False)
    evaluation = adopt.evaluate(found, lock)
    the_plan = adopt.plan(found, evaluation)
    assert the_plan["steps"] == [] and "another computer" in the_plan["refused"][0]
    steps = adopt.manual_steps(evaluation)
    assert any("git -C ComfyUI-KJNodes checkout 3f20054214fec9f9234fd3841ae6f1e4287948f6" in s for s in steps)
    assert any(s.startswith("Put rpg-v7.safetensors in ComfyUI/models/loras/") for s in steps)
    assert steps[-1] == "Restart ComfyUI."


def test_a_comfyui_older_than_krea_2_is_blocked(tmp_path, lock):
    evaluation = adopt.evaluate(_survey(tmp_path, version="0.25.9"), lock)
    assert not evaluation["ready"]
    assert "v0.26.0" in evaluation["blockers"][0]


def test_a_node_no_pack_provides_is_blocked(tmp_path, lock):
    info = copy.deepcopy(INFO)
    del info["ConditioningZeroOut"]
    evaluation = adopt.evaluate(_survey(tmp_path, info=info), lock)
    assert any("ConditioningZeroOut" in b for b in evaluation["blockers"])


def test_cards_are_described_not_judged(tmp_path, lock):
    cpu = adopt.evaluate(_survey(tmp_path, devices=[{"name": "cpu", "type": "cpu", "vram_gb": 0}]), lock)
    mac = adopt.evaluate(_survey(tmp_path, devices=[{"name": "mps", "type": "mps", "vram_gb": 34.4}]), lock)
    small = adopt.evaluate(_survey(tmp_path, devices=[{"name": "RTX 4070", "type": "cuda", "vram_gb": 12.9}]), lock)
    assert cpu["ready"] and mac["ready"] and small["ready"]
    assert "processor" in cpu["warnings"][0]
    assert "Apple" in mac["warnings"][0]
    assert "12.9 GB" in small["warnings"][0]


def test_the_environment_is_found_from_the_loaded_torch_not_the_executable(monkeypatch, tmp_path):
    env = tmp_path / "venv"
    monkeypatch.setattr(adopt, "_loaded_files", lambda port: [
        "/Library/Frameworks/Python.framework/Versions/3.12/Python",
        f"{env}/lib/python3.12/site-packages/torch/lib/libtorch_cpu.dylib"])
    assert adopt.environment_prefix("http://127.0.0.1:8188") == env
    monkeypatch.setattr(adopt, "_loaded_files", lambda port: [
        r"D:\ComfyUI_windows_portable\python_embeded\Lib\site-packages\torch\lib\c10.dll"])
    assert adopt.environment_prefix("http://127.0.0.1:8188") == Path(r"D:\ComfyUI_windows_portable\python_embeded")


def test_pip_adds_only_what_is_absent_and_refuses_a_python_without_torch(monkeypatch, tmp_path):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("pillow>=10.3.0\ncolor-matcher\nopencv-python-headless\n")
    calls = []
    monkeypatch.setattr(adopt, "installer_for", lambda python: [str(python), "-m", "pip"])
    frozen = [{"torch": "torch==2.10.0", "pillow": "pillow==11.0.0", "opencv-python": "opencv-python==4.10.0"},
              {"torch": "torch==2.10.0", "pillow": "pillow==11.0.0", "opencv-python": "opencv-python==4.10.0",
               "color-matcher": "color-matcher==0.5.0"}]
    monkeypatch.setattr(adopt, "_freeze", lambda prefix: frozen.pop(0))

    class Done:
        returncode = 0
        stdout = stderr = ""

    def run(argv, **kw):
        calls.append(argv)
        wanted = Path(argv[argv.index("-r") + 1]).read_text().split()
        kept = Path(argv[argv.index("-c") + 1]).read_text().split()
        calls.append((wanted, kept))
        return Done()

    monkeypatch.setattr(adopt, "_run", run)
    added = adopt._pip_install(Path("/env/bin/python"), requirements, lambda s: None)
    assert added == {"added": ["color-matcher"]}
    assert calls[1] == (["color-matcher"], ["torch==2.10.0", "pillow==11.0.0", "opencv-python==4.10.0"])

    monkeypatch.setattr(adopt, "_freeze", lambda prefix: {"pillow": "pillow==11.0.0"})
    with pytest.raises(adopt.AdoptError, match="no torch"):
        adopt._pip_install(Path("/usr/bin/python3"), requirements, lambda s: None)


def test_the_websocket_node_is_pinned_to_the_release_comfyui():
    pack = next(p for p in adopt.node_packs() if p["name"] == "websocket_image_save.py")
    spec = json.loads(adopt.SPEC.read_text(encoding="utf-8"))
    assert spec["comfyui"]["commit"] in pack["url"]
    assert len(pack["sha256"]) == 64
    assert "ComfyUI-Login" not in {p["name"] for p in adopt.node_packs()}


def test_the_restart_wait_ends_when_the_nodes_answer(monkeypatch):
    answers = [adopt.Unreachable("down"), {"Other": {}}, {"Krea2PromptWeight": {}}]
    said = []

    def answer(*args, **kwargs):
        value = answers.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(adopt, "_request", answer)
    adopt.wait_for_nodes("http://127.0.0.1:8188", "", {"Krea2PromptWeight"}, say=said.append, sleep=lambda s: None)
    assert said == ["ComfyUI is stopped. Start it again.",
                    "ComfyUI is back, but the new nodes did not load. Check its console for an error.",
                    "ComfyUI is back with the new nodes"]


def test_the_own_comfyui_choice_is_open_and_carries_its_warning():
    from server import ladder
    local = next(m for m in ladder.renderer_modes({}) if m["id"] == "local")
    assert not local.get("unavailable")
    assert "24 GB" in local["warn"] and "Castmaker Doctor" in local["warn"]


# ------------------------------------------------- the setup screens (server/local_comfy.py view)

def test_the_restart_moments_are_reported_in_order(monkeypatch):
    answers = [{"Other": {}}, adopt.Unreachable("down"), {"Other": {}}, {"Krea2PromptWeight": {}}]
    moments = []

    def answer(*args, **kwargs):
        value = answers.pop(0)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(adopt, "_request", answer)
    adopt.wait_for_nodes("http://127.0.0.1:8188", "", {"Krea2PromptWeight"}, say=lambda s: None,
                         sleep=lambda s: None, moment=moments.append)
    assert moments == ["waiting", "stopped", "failed", "loaded"]


def _assessed(tmp_path, lock, **survey):
    found = _survey(tmp_path, **survey)
    evaluation = adopt.evaluate(found, lock)
    return {"survey": found, "evaluation": evaluation, "plan": adopt.plan(found, evaluation), "error": ""}


@pytest.mark.parametrize("devices,verdict", [
    ([{"name": "cuda:0 NVIDIA GeForce RTX 4090 : cudaMallocAsync", "type": "cuda", "vram_gb": 25.4}], "ready"),
    ([{"name": "cuda:0 NVIDIA L4 : cudaMallocAsync", "type": "cuda", "vram_gb": 24.15}], "ready"),
    ([{"name": "cuda:0 NVIDIA GeForce RTX 3060 : cudaMallocAsync", "type": "cuda", "vram_gb": 12.6}], "small"),
    ([{"name": "mps", "type": "mps", "vram_gb": 38.6}], "apple"),
    ([{"name": "cpu", "type": "cpu", "vram_gb": 0}], "none"),
])
def test_the_card_check_reads_what_comfyui_reports(tmp_path, lock, devices, verdict):
    """An L4 reports 23034 MiB (24.15 GB): a literal 24 GiB floor would turn it away."""
    from server import local_comfy
    card = local_comfy.card(_assessed(tmp_path, lock, devices=devices), need_bytes=19_330_000_000)
    assert card["verdict"] == verdict
    assert "cuda:0" not in card["name"] and "cudaMallocAsync" not in card["name"]


def test_the_approval_lists_each_file_its_folder_and_size(tmp_path, lock):
    from server import local_comfy
    info = _without_lora(INFO, "rpg-v7.safetensors") if "rpg-v7.safetensors" in str(INFO) else INFO
    assessed = _assessed(tmp_path, lock, info=info)
    approval = local_comfy.approval(assessed)
    downloads = [s for s in assessed["plan"]["steps"] if s["kind"] == "model" and s["state"] == "download"]
    assert [f["name"] for f in approval["files"]] == [Path(s["path"]).name for s in downloads]
    assert all(f["folder"].startswith("models/") for f in approval["files"])
    assert approval["bytes"] == sum(s["bytes"] for s in downloads)


def test_discovery_finds_a_comfyui_on_a_usual_port_and_names_its_install(monkeypatch):
    from server import local_comfy
    stats = {"system": {"comfyui_version": "0.48.0", "python_version": "3.12.10 (main)", "embedded_python": True,
                        "argv": ["ComfyUI\\main.py"]},
             "devices": [{"name": "cuda:0 NVIDIA GeForce RTX 4090 : cudaMallocAsync", "type": "cuda", "vram_total": 25_393_692_672}]}
    folders = {"checkpoints": ["D:\\ComfyUI\\models\\checkpoints"], "custom_nodes": ["D:\\ComfyUI\\custom_nodes"]}

    def answer(url, path, token, timeout):
        if not url.endswith(":8000"):
            raise adopt.Unreachable("no")
        return stats if path == "/system_stats" else folders

    monkeypatch.setattr(adopt, "_request", answer)
    monkeypatch.setattr(local_comfy, "_found", None)
    found = local_comfy.discover({})
    assert [one["address"] for one in found] == ["127.0.0.1:8000"]
    one = found[0]
    assert one["install"] == "portable" and one["version"] == "0.48.0" and one["python"] == "3.12.10"
    assert one["memory_gb"] == 25.4 and one["nodes"] == "D:\\ComfyUI\\custom_nodes"
    assert one["models"] == "D:\\ComfyUI\\models"


def test_packages_installed_from_wheel_files_are_read_with_their_versions(monkeypatch):
    """Windows Portable: `pip freeze` prints `torch @ file:///...`; the listing must still find torch."""
    seen = []

    class Listed:
        returncode = 0
        stderr = ""
        stdout = "numpy==2.5.4\npillow==13.0.0\ntorch==2.14.1+cu130\n"

    def run(argv, **kw):
        seen.append(argv)
        return Listed()

    monkeypatch.setattr(adopt, "_run", run)
    pins = adopt._freeze(["python.exe", "-m", "pip"])
    assert seen[0][-2:] == ["list", "--format=freeze"]
    assert pins["torch"] == "torch==2.14.1+cu130" and pins["pillow"] == "pillow==13.0.0"
    assert adopt._pip(["uv", "pip", "--python", "py.exe"], "list", "--format=freeze") == \
        ["uv", "pip", "list", "--python", "py.exe", "--format=freeze"]


def test_the_approval_asks_for_a_token_a_file_needs_before_anything_starts(tmp_path, lock, monkeypatch):
    """Found on Windows 2026-12-11: without a Civitai token, Fix it for me stopped only after APPROVE."""
    from server import local_comfy
    assessed = _assessed(tmp_path, lock, info=_without_lora(INFO, "rpg-v7.safetensors"))
    monkeypatch.setattr(local_comfy, "_auth_by_path", lambda settings: {"loras/rpg-v7.safetensors": "civitai"})
    assert local_comfy.approval(assessed, {})["needs"] == ["CIVITAI_TOKEN"]
    monkeypatch.setattr(local_comfy, "credentials", lambda settings: {"civitai": "set", "huggingface": ""})
    assert local_comfy.approval(assessed, {})["needs"] == []


def test_the_debug_command_checks_an_own_comfyui_outside_the_server(tmp_path):
    survey = tmp_path / "survey.json"
    survey.write_text(json.dumps(_survey(tmp_path)), encoding="utf-8")
    script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from installer.local_comfy import adopt\n"
        "from server import local_comfy\n"
        "found = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
        "adopt.survey = lambda url, token: found\n"
        "result = local_comfy.assess({'FARM_DATA': sys.argv[2]})\n"
        "print(json.dumps({'error': result['error'], 'ready': result['evaluation']['ready'] if not result['error'] else None}))\n")
    done = subprocess.run([sys.executable, "-c", script, str(survey), str(tmp_path / "library")], cwd=ROOT,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == {"error": "", "ready": True}
