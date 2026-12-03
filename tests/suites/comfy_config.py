""""""
from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from farm import comfy_setup, graph, recipes
from farm.runpod import fetch, jobs
from installer import checks

TOKEN = "hf_a_token_that_must_never_appear_in_a_message"

BASE = "krea2_turbo_fp8_scaled.safetensors"
ENCODER = graph.CLIP_NAME
DECODER = graph.VAE_NAME
ADAPTERS = (
    "DarkestDnDKrea2Raw.safetensors",
    "krea2_darkbrush.safetensors",
)

ADAPTER = "example_adapter.safetensors"
LISTED_AFTER = (*ADAPTERS, ADAPTER)

PAYLOAD = b"castden-test-payload" * 60_000

def combo(options) -> list:
    """"""
    return [list(options), {}]

def typed(name: str) -> list:
    """"""
    return [name, {}]

def renderer_doc(*, unets=(BASE,), clips=(ENCODER,), vaes=(DECODER,),
                 loras=ADAPTERS, clip_types=(graph.CLIP_TYPE, "sdxl"),
                 samplers=("euler", "dpmpp_2m"),
                 schedulers=("simple", "karras"),
                 drop=(), edit=None) -> dict:
    """"""
    doc = {
        "UNETLoader": {"input": {"required": {
            "unet_name": combo(unets),
            "weight_dtype": combo(["default", "fp8_e4m3fn"])}}},
        "CLIPLoader": {"input": {
            "required": {"clip_name": combo(clips), "type": combo(clip_types)},
            "optional": {"device": combo(["default", "cpu"])}}},
        "VAELoader": {"input": {"required": {"vae_name": combo(vaes)}}},
        "LoraLoaderModelOnly": {"input": {"required": {
            "model": typed("MODEL"), "lora_name": combo(loras),
            "strength_model": typed("FLOAT")}}},
        "CLIPTextEncode": {"input": {"required": {
            "text": typed("STRING"), "clip": typed("CLIP")}}},
        "ConditioningZeroOut": {"input": {"required": {
            "conditioning": typed("CONDITIONING")}}},
        "EmptyLatentImage": {"input": {"required": {
            "width": typed("INT"), "height": typed("INT"),
            "batch_size": typed("INT")}}},
        "KSampler": {"input": {"required": {
            "model": typed("MODEL"), "seed": typed("INT"),
            "steps": typed("INT"), "cfg": typed("FLOAT"),
            "sampler_name": combo(samplers), "scheduler": combo(schedulers),
            "denoise": typed("FLOAT"), "positive": typed("CONDITIONING"),
            "negative": typed("CONDITIONING"),
            "latent_image": typed("LATENT")}}},
        "VAEDecode": {"input": {"required": {
            "samples": typed("LATENT"), "vae": typed("VAE")}}},
        "SaveImage": {"input": {"required": {
            "images": typed("IMAGE"), "filename_prefix": typed("STRING")}}},
        "CheckpointLoaderSimple": {"input": {"required": {
            "ckpt_name": combo([])}}},
    }
    for name in drop:
        doc.pop(name, None)
    if edit is not None:
        edit(doc)
    return doc

def offered(**kwargs) -> comfy_setup.Offered:
    return comfy_setup.read_offer(renderer_doc(**kwargs))

@pytest.fixture
def bank() -> recipes.Bank:
    """"""
    return recipes.load(bank=recipes.SHIPPED_BANK, packs=[])

def recipe(**over) -> dict:
    entry = {
        "id": "example", "label": "Example", "base": BASE, "engine": "ksampler",
        "steps": 12, "cfg": 1.0, "sampler": "euler", "scheduler": "simple",
        "loras": [],
    }
    entry.update(over)
    return entry

def write_bank(tmp_path: Path, *entries: dict) -> Path:
    """"""
    path = tmp_path / "bank.json"
    path.write_text(json.dumps({
        "kind": "recipe_pack", "format": 1, "recipes": list(entries),
    }), encoding="utf-8")
    return path

def written_bank(tmp_path: Path, *entries: dict) -> recipes.Bank:
    return recipes.load(bank=write_bank(tmp_path, *entries), packs=[])

def survey_of(offer, of_bank, *, catalogue=None) -> comfy_setup.Survey:
    return comfy_setup.survey_from(
        offer, of_bank, url="http://renderer.invalid",
        catalogue=catalogue if catalogue is not None else {})

def row_of(found: comfy_setup.Survey, row_id: str) -> comfy_setup.Row:
    return next(row for row in comfy_setup.rows(found) if row.id == row_id)

def source_of(entry: dict) -> fetch.Source:
    """"""
    made = fetch._source_from(entry, "a test")
    assert isinstance(made, fetch.Source), made
    return made

class _State:
    """"""

    def __init__(self) -> None:
        self.object_info: dict = {}
        self.object_info_status = 200
        self.bodies: dict[str, tuple[int, str, bytes]] = {}

        self.once: dict[str, tuple[int, str, bytes]] = {}
        self.redirect: dict[str, str] = {}
        self.seen: list[tuple[str, str]] = []
        self.ranges: list[str] = []

class _Stub(BaseHTTPRequestHandler):
    state: _State

    def log_message(self, *args):  # noqa: ANN002, ANN003
        """"""

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        state = type(self).state
        path = self.path.split("?")[0]
        state.seen.append((path, self.headers.get("Authorization") or ""))
        asked_for = self.headers.get("Range") or ""
        if asked_for:
            state.ranges.append(asked_for)
        if path == "/object_info":
            if state.object_info_status != 200:
                return self._send(state.object_info_status, "text/plain",
                                  b"not now")
            return self._send(200, "application/json",
                              json.dumps(state.object_info).encode())
        if path in state.once:
            code, content_type, body = state.once.pop(path)
            return self._send(code, content_type, body)
        if path in state.redirect:
            self.send_response(302)
            self.send_header("location", state.redirect[path])
            self.send_header("content-length", "0")
            self.end_headers()
            return
        if path in state.bodies:
            code, content_type, body = state.bodies[path]
            if code == 200 and asked_for.startswith("bytes="):

                start = int(asked_for[len("bytes="):].split("-")[0])
                rest = body[start:]
                self.send_response(206)
                self.send_header("content-type", content_type)
                self.send_header(
                    "content-range",
                    f"bytes {start}-{len(body) - 1}/{len(body)}")
                self.send_header("content-length", str(len(rest)))
                self.end_headers()
                self.wfile.write(rest)
                return
            return self._send(code, content_type, body)
        return self._send(404, "text/plain", b"nothing here")

class _Host:
    def __init__(self) -> None:
        self.state = _State()

        class Handler(_Stub):
            state = self.state

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def paths(self) -> list[str]:
        return [path for path, _ in self.state.seen]

@pytest.fixture
def host():
    one = _Host()
    yield one
    one.close()

@pytest.fixture
def mirror():
    """"""
    one = _Host()
    yield one
    one.close()

class Recorder:
    """"""

    def __init__(self) -> None:
        self.said: list[str] = []
        self.steps = 0

    def say(self, sentence: str) -> None:
        self.said.append(sentence)

    def finished_step(self) -> None:
        self.steps += 1

def models_dir(tmp_path: Path, *, older_names: bool = False) -> Path:
    """"""
    root = tmp_path / "ComfyUI" / "models"
    encoders = root / ("clip" if older_names else "text_encoders")
    encoders.mkdir(parents=True)
    (encoders / ENCODER).write_bytes(PAYLOAD)
    return root

def point_at(monkeypatch, host: _Host) -> None:
    """"""
    monkeypatch.setitem(fetch.HOST_ADDRESS, fetch.HUGGINGFACE, host.url)
    monkeypatch.setitem(fetch.HOST_ADDRESS, fetch.CIVITAI, host.url)

    monkeypatch.setattr(fetch, "BACKOFF_SECONDS", 0)

def small_shipped(monkeypatch) -> None:
    """"""
    monkeypatch.setattr(fetch, "SHIPPED", tuple(
        {"source": "huggingface", "repo": "Castden-Test/trio",
         "revision": "main", "file": f"{folder}/{name}",
         "dest": f"models/{folder}", "bytes": len(PAYLOAD)}
        for name, folder in ((BASE, "diffusion_models"),
                             (ENCODER, "text_encoders"),
                             (DECODER, "vae"))))

def hf_entry(name: str = ADAPTER, size: int = len(PAYLOAD), *,
             repo: str = "Example-Org/example-pack", sha: str = "",
             token_env: str = "", licence: dict | None = None,
             dest: str = "models/loras") -> dict:
    entry: dict = {"source": "huggingface", "repo": repo, "revision": "main",
                   "file": name, "dest": dest, "bytes": size}
    if sha:
        entry["sha256"] = sha
    if token_env:
        entry["token_env"] = token_env
    if licence:
        entry["licence"] = licence
    return entry

def hf_path(entry: dict) -> str:
    return (f"/{entry['repo']}/resolve/{entry.get('revision', 'main')}/"
            f"{entry['file']}")

def write_pack(tmp_path: Path, *models: dict) -> Path:
    path = tmp_path / "sources.json"
    path.write_text(json.dumps({
        "kind": "recipe_pack", "format": 1, "models": list(models),
    }), encoding="utf-8")
    return path

@dataclass
class Stocked:
    """"""

    todo: comfy_setup.Plan
    settings: dict
    entry: dict
    root: Path
    bank: Path
    pack: Path
    survey: comfy_setup.Survey
    proved: comfy_setup.Root

def stocked(tmp_path, monkeypatch, host, *, entry=None, recipes_in=None,
            loras=ADAPTERS, listed_after=ADAPTERS, settings=None,
            serve=True) -> Stocked:
    """"""
    entry = hf_entry() if entry is None else entry
    point_at(monkeypatch, host)
    small_shipped(monkeypatch)
    if serve:
        host.state.bodies[hf_path(entry)] = (
            200, "application/octet-stream", PAYLOAD)

    bank_path = write_bank(tmp_path, *(recipes_in or [
        recipe(id="example", loras=[[ADAPTER, 0.8]])]))
    pack_path = write_pack(tmp_path, entry)
    root = models_dir(tmp_path)

    setting = {"COMFY_URL": host.url, "COMFY_MODELS_DIR": str(root)}
    setting.update(settings or {})

    doc = renderer_doc(loras=loras)
    offer = comfy_setup.read_offer(doc)
    loaded = recipes.load(bank=bank_path, packs=[pack_path])
    known = fetch.catalogue(bank=bank_path, packs=[pack_path])
    found = comfy_setup.survey_from(offer, loaded, url=host.url,
                                    catalogue=known)
    proved = comfy_setup.prove_root(setting, offer)
    todo = comfy_setup.plan(found, proved, setting, bank=bank_path,
                            packs=[pack_path])

    host.state.object_info = renderer_doc(loras=listed_after)
    return Stocked(todo=todo, settings=setting, entry=entry, root=root,
                   bank=bank_path, pack=pack_path, survey=found, proved=proved)

class TestTheStopIsRealOrThereIsNoStop:
    def test_a_correctly_provisioned_machine_is_not_stopped(self, bank) -> None:
        """"""
        found = survey_of(offered(), bank)
        assert found.measured
        assert found.blocking == ()
        assert found.ready
        assert sorted(found.renderable) == sorted(bank.recipes)
        assert row_of(found, "models").status == comfy_setup.PASS

    def test_the_machine_that_passed_would_have_failed_the_old_question(self) -> None:
        """"""
        offer = offered()
        assert offer.options[("CheckpointLoaderSimple", "ckpt_name")] == ()
        assert BASE in offer.options[("UNETLoader", "unet_name")]

    def test_a_base_in_the_wrong_loader_does_not_count(self, bank) -> None:
        """"""
        found = survey_of(offered(unets=()), bank)
        missing = [gap for gap in found.blocking if gap.want.value == BASE]
        assert len(missing) == 1
        assert missing[0].want.node == "UNETLoader"
        assert missing[0].want.field == "unet_name"
        assert missing[0].want.folder == "models/diffusion_models"
        assert not found.ready

    def test_the_adapter_question_is_asked_of_the_node_that_is_emitted(self, bank) -> None:
        """"""
        asked = {(want.node, want.field) for want in comfy_setup.wants(bank)}
        assert ("LoraLoaderModelOnly", "lora_name") in asked
        assert ("LoraLoader", "lora_name") not in asked

    def test_the_encoder_the_vae_and_the_family_are_all_checked(self, bank) -> None:
        """"""
        asked = {(want.node, want.field, want.value)
                 for want in comfy_setup.wants(bank)}
        assert ("CLIPLoader", "clip_name", graph.CLIP_NAME) in asked
        assert ("CLIPLoader", "type", graph.CLIP_TYPE) in asked
        assert ("VAELoader", "vae_name", graph.VAE_NAME) in asked

    def test_a_missing_encoder_stops_the_machine(self, bank) -> None:
        found = survey_of(offered(clips=()), bank)
        assert [gap.want.value for gap in found.blocking] == [graph.CLIP_NAME]
        assert row_of(found, "models").status == comfy_setup.FAIL

    def test_an_encoder_family_the_build_does_not_have_is_not_a_file(self, bank) -> None:
        """"""
        found = survey_of(offered(clip_types=("sdxl",)), bank)
        gap = next(gap for gap in found.blocking if gap.want.field == "type")
        assert gap.want.kind == comfy_setup.OPTION
        assert gap.source is None
        assert row_of(found, "models").status == comfy_setup.PASS
        assert row_of(found, "nodes").status == comfy_setup.FAIL

    def test_a_sampler_the_build_does_not_have_is_reported(self, bank) -> None:
        found = survey_of(offered(samplers=("dpmpp_2m",)), bank)
        gap = next(gap for gap in found.blocking
                   if gap.want.field == "sampler_name")
        assert gap.want.kind == comfy_setup.OPTION
        assert "euler" in gap.summary

class TestNothingIsDeclaredHere:
    def test_every_loader_field_the_builder_emits_is_asked_about(self, bank) -> None:
        asked = {(want.node, want.field) for want in comfy_setup.wants(bank)}
        for pair in comfy_setup.FOLDERS:
            assert pair in asked, f"{pair} is in the folder table and unasked"

    def test_the_folder_table_names_no_node_the_builder_cannot_emit(self, bank) -> None:
        """"""
        emitted = {want.node for want in comfy_setup.wants(bank)}
        for node, _field in comfy_setup.FOLDERS:
            assert node in emitted
        assert not any(node == "CheckpointLoaderSimple"
                       for node, _ in comfy_setup.FOLDERS)

    def test_a_new_recipe_is_covered_without_touching_this_module(self, tmp_path) -> None:
        """"""
        fresh = written_bank(tmp_path, recipe(
            id="new-one", base="an_unheard_of_base.safetensors",
            loras=[["an_unheard_of_adapter.safetensors", 0.5]]))
        values = {want.value: want for want in comfy_setup.wants(fresh)}
        assert values["an_unheard_of_base.safetensors"].node == "UNETLoader"
        assert values["an_unheard_of_adapter.safetensors"].node == \
            "LoraLoaderModelOnly"

    def test_this_module_holds_no_model_filename_of_its_own(self, bank) -> None:
        """"""
        source = Path(comfy_setup.__file__).read_text(encoding="utf-8")
        named = {want.value for want in comfy_setup.wants(bank)
                 if want.kind == comfy_setup.FILE}
        assert named, "the shipped bank should name some files"
        for name in named:
            assert name not in source

    def test_one_file_wanted_by_four_recipes_says_so_once(self, bank) -> None:
        want = next(one for one in comfy_setup.wants(bank) if one.value == BASE)
        assert len(want.recipes) == len(bank.recipes)
        found = survey_of(offered(unets=()), bank)
        gap = next(one for one in found.blocking if one.want.value == BASE)
        assert "4 recipes" in gap.summary

    def test_an_unfilled_slot_never_becomes_a_missing_file(self, bank) -> None:
        """"""
        assert bank.unfilled_slots(), "the shipped bank should have empty slots"
        for want in comfy_setup.wants(bank):
            assert not want.value.startswith("@")

class TestAnUnaskedQuestionIsNeverAFailure:
    def test_a_missing_node_class_is_reported_as_a_node_not_a_file(self, bank) -> None:
        found = survey_of(offered(drop=("LoraLoaderModelOnly",)), bank)
        kinds = {gap.want.kind for gap in found.blocking}
        assert kinds == {comfy_setup.NODE}
        assert row_of(found, "nodes").status == comfy_setup.FAIL

    def test_files_behind_a_missing_loader_are_amber_and_never_green(
            self, bank) -> None:
        """"""
        found = survey_of(offered(drop=("LoraLoaderModelOnly",)), bank)
        row = row_of(found, "models")
        assert row.status == comfy_setup.NOTE
        assert "could not be checked" in row.summary
        assert row.fix.strip()
        for name in ADAPTERS:
            assert name in row.summary or name in row.detail

    def test_an_absent_node_does_not_also_report_every_field_it_holds(self, bank) -> None:
        """"""
        found = survey_of(offered(drop=("UNETLoader",)), bank)
        assert [gap.want.value for gap in found.blocking] == ["UNETLoader"]

    def test_a_node_without_the_input_this_build_uses_is_amber(self, bank) -> None:
        def strip(doc):
            doc["UNETLoader"]["input"]["required"].pop("unet_name")

        found = survey_of(offered(edit=strip), bank)
        assert found.blocking == ()
        assert [gap.want.field for gap in found.unmeasured] == ["unet_name"]

        assert row_of(found, "models").status == comfy_setup.NOTE
        assert BASE in row_of(found, "models").summary
        assert row_of(found, "nodes").status == comfy_setup.NOTE

    def test_a_field_shape_this_build_does_not_know_is_amber(self, bank) -> None:
        """"""
        def rewrite(doc):
            doc["KSampler"]["input"]["required"]["sampler_name"] = {
                "type": "COMBO", "options": ["euler"]}

        found = survey_of(offered(edit=rewrite), bank)
        assert found.blocking == ()
        assert any(gap.want.field == "sampler_name"
                   for gap in found.unmeasured)

    def test_a_renderer_that_will_not_list_its_models_is_amber(
            self, bank) -> None:
        """"""
        def free_text(doc):
            doc["UNETLoader"]["input"]["required"]["unet_name"] = typed("STRING")

        found = survey_of(offered(edit=free_text), bank)
        assert found.blocking == ()
        noted = next(gap for gap in found.unmeasured
                     if gap.want.value == BASE)
        assert "not checked either way" in noted.summary
        assert "models/diffusion_models" in " ".join(noted.fix)
        assert row_of(found, "models").status == comfy_setup.NOTE
        assert row_of(found, "nodes").status == comfy_setup.NOTE

    def test_a_free_text_field_is_not_a_finding_at_all(self, bank) -> None:
        """"""
        found = survey_of(offered(), bank)
        assert found.gaps == ()

    def test_a_renderer_that_never_answered_grades_amber_everywhere(self, bank) -> None:
        found = comfy_setup.Survey(
            url="http://renderer.invalid", refusal="it is not running",
            wants=comfy_setup.wants(bank), measured=False,
            built=tuple(sorted(bank.recipes)))
        assert not found.ready
        assert [row.status for row in comfy_setup.rows(found)][:2] == \
            [comfy_setup.NOTE, comfy_setup.NOTE]
        assert "it is not running" in row_of(found, "models").summary

    def test_an_unreachable_renderer_still_answers_what_it_can(self) -> None:
        found = comfy_setup.survey({"COMFY_URL": "http://127.0.0.1:1"})
        assert not found.measured
        assert found.refusal
        assert found.wants, "the bank is readable without a renderer"
        assert found.gaps == (), "nothing may be called missing unmeasured"

    def test_a_renderer_behind_a_login_is_not_reported_as_broken(
            self, host) -> None:
        """"""
        host.state.object_info_status = 401
        with pytest.raises(comfy_setup.SetupError) as raised:
            comfy_setup.fetch_offer({"COMFY_URL": host.url})
        assert comfy_setup.TOKEN_KEY in str(raised.value)

    def test_an_address_that_is_not_an_address_is_a_sentence_not_a_crash(
            self, tmp_path) -> None:
        """"""
        typo = {"COMFY_URL": "http://renderer.invalid:8188x"}
        with pytest.raises(comfy_setup.SetupError) as raised:
            comfy_setup.fetch_offer(typo)
        assert comfy_setup.URL_KEY in str(raised.value)

        found = comfy_setup.survey(typo, bank=write_bank(tmp_path, recipe()),
                                   packs=[])
        assert not found.measured and found.refusal
        assert comfy_setup.rows(found)[0].status == comfy_setup.NOTE

        ruling = comfy_setup.decide(typo, bank=write_bank(tmp_path, recipe()),
                                    packs=[])
        assert not ruling.survey.measured
        assert ruling.plan.empty

class TestARecipeTheBuilderRefuses:
    def test_it_is_reported_and_the_rest_of_the_bank_survives(self, tmp_path) -> None:
        fresh = written_bank(
            tmp_path,
            recipe(id="good"),
            recipe(id="bad", engine="clownshark"))
        found = survey_of(offered(), fresh)
        assert [rid for rid, _ in found.unbuildable] == ["bad"]
        assert found.built == ("good",)
        assert found.renderable == ("good",)
        row = row_of(found, "recipes")
        assert row.status == comfy_setup.NOTE
        assert "clownshark" in row.detail

    def test_a_bank_where_nothing_builds_is_a_hard_stop(self, tmp_path) -> None:
        fresh = written_bank(tmp_path, recipe(id="bad", engine="clownshark"))
        found = survey_of(offered(), fresh)
        assert row_of(found, "recipes").status == comfy_setup.FAIL
        assert not found.ready

    def test_a_recipe_with_no_base_is_refused_by_name(self, tmp_path) -> None:
        fresh = written_bank(tmp_path, recipe(id="bare", base=""))
        found = survey_of(offered(), fresh)
        assert [rid for rid, _ in found.unbuildable] == ["bare"]

class TestTheRowsTheLadderCanPrint:
    def test_the_three_words_are_the_ones_the_ladder_already_maps(self) -> None:
        """"""
        assert (comfy_setup.PASS, comfy_setup.NOTE, comfy_setup.FAIL) == \
            (checks.PASS, checks.NOTE, checks.FAIL)

    def test_there_are_exactly_three_and_they_are_always_three(self, bank) -> None:
        for offer in (offered(), offered(unets=(), loras=(), drop=("KSampler",))):
            drawn = comfy_setup.rows(survey_of(offer, bank))
            assert [row.id for row in drawn] == ["models", "nodes", "recipes"]

    def test_every_failure_carries_a_remedy(self, bank, tmp_path) -> None:
        """"""
        banks = [bank, written_bank(tmp_path, recipe(id="bad", engine="reid"))]
        offers = [offered(unets=(), clips=(), loras=()),
                  offered(drop=("KSampler", "LoraLoaderModelOnly")),
                  offered(samplers=("dpmpp_2m",))]
        for one in banks:
            for offer in offers:
                for row in comfy_setup.rows(survey_of(offer, one)):
                    if row.status == comfy_setup.FAIL:
                        assert row.fix.strip(), f"{row.id} fails with no remedy"

    def test_a_gap_nothing_can_fetch_says_where_to_put_it_by_hand(self, bank) -> None:
        found = survey_of(offered(unets=()), bank)
        gap = next(one for one in found.blocking if one.want.value == BASE)
        joined = " ".join(gap.fix)
        assert "models/diffusion_models" in joined
        assert "models/unet" in joined, "the rename has to be in the sentence"

    def test_the_rename_is_carried_in_prose_and_not_in_the_path(self) -> None:
        assert comfy_setup.folder_for("CLIPLoader", "clip_name") == \
            "models/text_encoders"
        assert "models/clip" in comfy_setup.folder_words("models/text_encoders")
        assert comfy_setup.folder_words("models/loras") == "models/loras"

class TestANodeClassNamesItsPack:
    def test_a_pack_the_origin_recorded_is_named_with_its_address(self) -> None:
        """"""
        found = comfy_setup.node_pack_for("FaceDetailer")
        assert found is not None
        assert found.pack == "ComfyUI-Impact-Pack"
        assert found.repository.endswith("ComfyUI-Impact-Pack.git")
        assert found.pack in found.where and found.repository in found.where

    def test_a_pack_shipped_in_an_image_is_named_without_inventing_one(self) -> None:
        """"""
        found = comfy_setup.node_pack_for("ClownsharKSampler_Beta")
        assert found is not None and found.pack == "RES4LYF"
        assert found.repository == ""
        assert found.where == "RES4LYF"

    def test_the_remedy_for_a_known_class_names_the_pack(self) -> None:
        said = comfy_setup._node_remedy("UltralyticsDetectorProvider")
        assert "ComfyUI-Impact-Subpack" in said
        assert "custom_nodes" in said
        assert "restart" in said

    def test_the_remedy_for_an_unknown_class_invents_nothing(self) -> None:
        assert comfy_setup.node_pack_for("SomeNodeNobodyWroteDown") is None
        said = comfy_setup._node_remedy("SomeNodeNobodyWroteDown")
        assert "SomeNodeNobodyWroteDown" in said
        assert "ComfyUI Manager" in said
        for pack in comfy_setup.NODE_PACKS.values():
            assert pack.pack not in said

    def test_the_row_a_stopped_operator_reads_carries_the_pack(
            self, bank, monkeypatch) -> None:
        """"""
        monkeypatch.setitem(
            comfy_setup.NODE_PACKS, "LoraLoaderModelOnly",
            comfy_setup.NodePack("Example-Pack",
                                 "https://example.invalid/pack.git"))
        row = row_of(survey_of(offered(drop=("LoraLoaderModelOnly",)), bank),
                     "nodes")
        assert row.status == comfy_setup.FAIL
        assert "Example-Pack" in row.fix

    def test_a_core_class_is_never_given_a_pack_it_does_not_come_from(
            self, bank) -> None:
        row = row_of(survey_of(offered(drop=("LoraLoaderModelOnly",)), bank),
                     "nodes")
        assert "ComfyUI Manager" in row.fix
        for pack in comfy_setup.NODE_PACKS.values():
            assert pack.pack not in row.fix

    def test_every_recorded_pack_belongs_to_something_this_build_cannot_render(
            self) -> None:
        """"""
        core = {"UNETLoader", "CLIPLoader", "VAELoader", "LoraLoaderModelOnly",
                "KSampler", "CLIPTextEncode", "ConditioningZeroOut",
                "EmptyLatentImage", "VAEDecode", "SaveImage"}
        assert set(comfy_setup.NODE_PACKS) & core == set()
        assert set(comfy_setup.NODE_PACKS) & set(graph.ENGINES) == set()

class TestNothingIsWrittenIntoAnUnprovenDirectory:
    def test_with_no_directory_nominated_nothing_is_proved(self) -> None:
        root = comfy_setup.prove_root({}, offered())
        assert not root.proven
        assert comfy_setup.MODELS_DIR_KEY in root.refusal

    def test_a_directory_that_is_not_there_is_refused(self, tmp_path) -> None:
        root = comfy_setup.prove_root(
            {"COMFY_MODELS_DIR": str(tmp_path / "nowhere")}, offered())
        assert not root.proven
        assert "not a directory" in root.refusal

    def test_a_directory_holding_none_of_the_renderers_files_is_refused(
            self, tmp_path) -> None:
        """"""
        (tmp_path / "models" / "text_encoders").mkdir(parents=True)
        root = comfy_setup.prove_root(
            {"COMFY_MODELS_DIR": str(tmp_path / "models")}, offered())
        assert not root.proven
        assert "could not be proved" in root.refusal

    def test_a_file_the_renderer_lists_proves_the_directory(self, tmp_path) -> None:
        where = models_dir(tmp_path)
        root = comfy_setup.prove_root({"COMFY_MODELS_DIR": str(where)},
                                      offered())
        assert root.proven
        assert root.path == where
        assert ENCODER in root.proven_by

    def test_the_comfyui_directory_above_it_is_accepted_too(self, tmp_path) -> None:
        where = models_dir(tmp_path)
        root = comfy_setup.prove_root(
            {"COMFY_MODELS_DIR": str(where.parent)}, offered())
        assert root.proven and root.path == where

    def test_the_older_folder_name_proves_it_as_well(self, tmp_path) -> None:
        where = models_dir(tmp_path, older_names=True)
        root = comfy_setup.prove_root({"COMFY_MODELS_DIR": str(where)},
                                      offered())
        assert root.proven
        assert comfy_setup.directory_for(where, "models/text_encoders").name == \
            "clip"

    def test_an_unproven_directory_makes_every_gap_a_by_hand_one(
            self, bank) -> None:
        known = {ADAPTERS[0]: source_of(hf_entry(ADAPTERS[0]))}
        found = survey_of(offered(loras=ADAPTERS[1:]), bank, catalogue=known)
        assert found.automatic, "a source is named for it"
        todo = comfy_setup.plan(found, comfy_setup.prove_root({}, offered()), {})
        assert todo.empty
        assert todo.items == ()
        assert len(todo.by_hand) == len(found.blocking)
        demoted = next(one for one in todo.by_hand
                       if one.want.value == ADAPTERS[0])
        assert comfy_setup.MODELS_DIR_KEY in " ".join(demoted.fix)

    def test_an_unproven_directory_never_reaches_the_fetcher_at_all(
            self, bank, monkeypatch) -> None:
        """"""
        def refuse(*args, **kwargs):
            raise AssertionError("fetch.plan was called with no proved root")

        monkeypatch.setattr(fetch, "plan", refuse)
        found = survey_of(offered(unets=()), bank)
        todo = comfy_setup.plan(found, comfy_setup.prove_root({}, offered()), {})
        assert todo.items == ()
        assert todo.models_dir == ""

    def test_a_models_directory_the_fetcher_refuses_is_one_sentence(
            self, bank, tmp_path, monkeypatch) -> None:
        """"""
        def refuse(*args, **kwargs):
            raise fetch.FetchError("that directory cannot be used: it is a file")

        monkeypatch.setattr(fetch, "plan", refuse)
        where = models_dir(tmp_path)
        offer = offered(unets=())
        found = survey_of(offer, bank)
        proved = comfy_setup.prove_root({"COMFY_MODELS_DIR": str(where)}, offer)
        todo = comfy_setup.plan(found, proved, {})
        assert todo.items == ()
        assert "cannot be used" in todo.sentence
        assert all("cannot be used" in " ".join(one.fix) for one in todo.by_hand)

class TestThePlanIsAgreedBeforeAnythingMoves:
    def test_a_gap_with_no_source_never_becomes_an_item(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host,
                      entry=hf_entry("something_else.safetensors"))
        assert one.todo.items == ()
        missing = next(gap for gap in one.todo.by_hand
                       if gap.want.value == ADAPTER)
        assert "models/loras" in " ".join(missing.fix)

    def test_a_source_naming_an_unlisted_host_never_becomes_an_item(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        entry = {"source": "somewhere-else", "file": ADAPTER, "repo": "x/y",
                 "dest": "models/loras", "bytes": len(PAYLOAD)}
        one = stocked(tmp_path, monkeypatch, host, entry=entry, serve=False)
        assert one.todo.items == ()
        assert any(one.entry["file"] in gap.why or ADAPTER in " ".join(gap.fix)
                   for gap in one.todo.by_hand)

    def test_the_base_two_recipes_need_comes_before_the_adapter_one_needs(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        point_at(monkeypatch, host)
        small_shipped(monkeypatch)
        bank_path = write_bank(tmp_path,
                               recipe(id="one", loras=[[ADAPTER, 0.8]]),
                               recipe(id="two"))
        pack_path = write_pack(tmp_path, hf_entry())
        root = models_dir(tmp_path)
        setting = {"COMFY_MODELS_DIR": str(root)}

        offer = offered(unets=(), loras=())
        loaded = recipes.load(bank=bank_path, packs=[pack_path])
        found = comfy_setup.survey_from(
            offer, loaded, url="http://renderer.invalid",
            catalogue=fetch.catalogue(bank=bank_path, packs=[pack_path]))
        todo = comfy_setup.plan(found, comfy_setup.prove_root(setting, offer),
                                setting, bank=bank_path, packs=[pack_path])

        assert [item.name for item in todo.items] == [BASE, ADAPTER]
        assert todo.items[0].into.name == "diffusion_models"
        assert todo.items[1].into.name == "loras"
        assert todo.total_bytes == 2 * len(PAYLOAD)
        assert "MB" in todo.sentence
        assert str(root) in todo.sentence

    def test_the_licence_is_on_the_screen_before_the_button(
            self, tmp_path, monkeypatch, host) -> None:
        terms = {"name": "example-licence-1.0",
                 "url": "https://example.invalid/licence"}
        one = stocked(tmp_path, monkeypatch, host,
                      entry=hf_entry(licence=terms))
        assert [held.filename for held in one.todo.licences] == [ADAPTER]
        assert one.todo.licences[0].terms == terms
        assert one.todo.licences[0].sentence

    def test_a_licence_for_a_file_this_run_will_not_move_is_not_shown(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, loras=LISTED_AFTER)
        assert one.todo.items == ()
        assert one.todo.licences == ()

    def test_what_it_costs_is_stated_and_never_estimated(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host,
                      settings={"RUNPOD_API_KEY": "a-key"})
        assert "hourly rate" in one.todo.cost_sentence
        assert "stop at any point" in one.todo.cost_sentence
        for forbidden in ("minute", "hour or", "roughly ", "about a"):
            assert forbidden not in one.todo.cost_sentence

    def test_a_local_machine_is_told_the_transfer_bills_nothing(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host)
        assert "nothing is billed" in one.todo.cost_sentence

    def test_a_plan_reports_one_step_per_file_plus_the_proof(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host)
        assert len(one.todo.items) == 1
        assert comfy_setup.steps_for(one.todo) == len(one.todo.items) + 1

    def test_how_much_room_there_is_is_stated_and_never_claimed(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        assert one.todo.space is not None
        assert one.todo.space.sentence
        assert one.todo.space.sentence in one.todo.sentence

    def test_a_known_shortage_is_said_in_front_of_the_button(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        cramped = fetch.Space(True, 10, len(PAYLOAD), "the filesystem",
                              "10 bytes free where the models go.")
        said = comfy_setup._cost_sentence(list(one.todo.items), {}, cramped)
        assert "not enough room" in said
        assert cramped.sentence in said
        assert "refuse the whole run" in said
        assert "Nothing here stops you" not in said

    def test_a_run_the_fetcher_refuses_whole_says_why_and_says_it_once(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        cramped = fetch.Space(True, 10, len(PAYLOAD), "the filesystem",
                              "10 bytes free where the models go.")
        todo = replace(one.todo,
                       fetched=replace(one.todo.fetched, space=cramped))

        done = comfy_setup.close(todo, one.settings)

        assert hf_path(one.entry) not in host.paths(), "nothing may be fetched"
        assert not done.complete
        assert done.bytes_moved == 0
        assert cramped.sentence in done.sentence
        said = " ".join(done.still_missing[0].fix)
        assert cramped.sentence in said
        assert "nothing said why" not in said

    def test_room_nobody_measured_is_never_dressed_up_as_a_shortage(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host)
        unknown = fetch.Space(False, 0, len(PAYLOAD), "nothing",
                              "How much room the volume has was not measured.")
        said = comfy_setup._cost_sentence(list(one.todo.items), {}, unknown)
        assert "not enough room" not in said

    def test_a_by_hand_gap_never_prints_the_same_remedy_twice(
            self, bank) -> None:
        """"""
        found = survey_of(offered(drop=("LoraLoaderModelOnly",)), bank)
        todo = comfy_setup.plan(found, comfy_setup.prove_root({}, offered()), {})
        for gap in todo.by_hand:
            assert len(gap.fix) == len(set(gap.fix))

    def test_a_download_part_way_here_is_continued_not_restarted(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        point_at(monkeypatch, host)
        small_shipped(monkeypatch)
        bank_path = write_bank(tmp_path, recipe(id="one"))
        root = models_dir(tmp_path, older_names=True)
        (root / "unet").mkdir()
        canonical = root / "diffusion_models"
        canonical.mkdir()
        (canonical / f"{BASE}{fetch.PART_SUFFIX}").write_bytes(PAYLOAD[:1000])
        setting = {"COMFY_MODELS_DIR": str(root)}

        offer = offered(unets=())
        loaded = recipes.load(bank=bank_path, packs=[])
        found = comfy_setup.survey_from(
            offer, loaded, url="http://renderer.invalid",
            catalogue=fetch.catalogue(bank=bank_path, packs=[]))
        todo = comfy_setup.plan(found, comfy_setup.prove_root(setting, offer),
                                setting, bank=bank_path, packs=[])
        assert todo.items[0].into == canonical
        assert todo.items[0].fetched.state == fetch.PARTIAL
        assert todo.items[0].fetched.have_bytes == 1000
        assert todo.items[0].bytes == len(PAYLOAD) - 1000, \
            "the plan must price the remainder, not the whole file again"
        assert todo.total_bytes == len(PAYLOAD) - 1000

    def test_the_older_folder_name_is_where_the_bytes_are_aimed(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        point_at(monkeypatch, host)
        small_shipped(monkeypatch)
        bank_path = write_bank(tmp_path, recipe(id="one"))
        root = models_dir(tmp_path, older_names=True)
        (root / "unet").mkdir()
        setting = {"COMFY_MODELS_DIR": str(root)}

        offer = offered(unets=())
        loaded = recipes.load(bank=bank_path, packs=[])
        found = comfy_setup.survey_from(
            offer, loaded, url="http://renderer.invalid",
            catalogue=fetch.catalogue(bank=bank_path, packs=[]))
        todo = comfy_setup.plan(found, comfy_setup.prove_root(setting, offer),
                                setting, bank=bank_path, packs=[])
        assert [item.name for item in todo.items] == [BASE]
        assert todo.items[0].into.name == "unet"

class TestTheCredentialGoesNowhereItShouldNot:
    def test_a_gated_source_with_no_token_is_never_attempted(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        entry = hf_entry(token_env="CIVITAI_TOKEN")
        one = stocked(tmp_path, monkeypatch, host, entry=entry)
        assert one.todo.items == (), "it must not be offered as fetchable"
        refused = next(gap for gap in one.todo.by_hand
                       if gap.want.value == ADAPTER)
        assert "CIVITAI_TOKEN" in refused.remedy
        assert hf_path(entry) not in host.paths(), "it must not have asked"

    def test_a_civitai_entry_needs_a_token_without_being_asked(self) -> None:
        made = source_of({"source": "civitai", "version_id": 7,
                          "file": "x.safetensors", "dest": "models/loras",
                          "bytes": 10_000_000})
        assert made.gated and made.token_env == "CIVITAI_TOKEN"

    def test_a_public_huggingface_entry_needs_none(self) -> None:
        assert source_of(hf_entry()).gated is False

    def test_the_token_is_carried_on_the_item_the_operator_is_shown(
            self, tmp_path, monkeypatch, host) -> None:
        entry = hf_entry(token_env="HUGGINGFACE_TOKEN")
        one = stocked(tmp_path, monkeypatch, host, entry=entry,
                      settings={"HUGGINGFACE_TOKEN": TOKEN})
        assert [item.token_env for item in one.todo.items] == \
            ["HUGGINGFACE_TOKEN"]

    def test_the_token_reaches_the_named_host_and_not_the_redirect_target(
            self, tmp_path, monkeypatch, host, mirror) -> None:
        """"""
        entry = hf_entry(token_env="HUGGINGFACE_TOKEN")
        one = stocked(tmp_path, monkeypatch, host, entry=entry,
                      settings={"HUGGINGFACE_TOKEN": TOKEN},
                      listed_after=LISTED_AFTER)
        host.state.bodies.pop(hf_path(entry))
        host.state.redirect[hf_path(entry)] = f"{mirror.url}/delivery/blob"
        mirror.state.bodies["/delivery/blob"] = (
            200, "application/octet-stream", PAYLOAD)

        done = comfy_setup.close(one.todo, one.settings)

        assert dict(host.state.seen)[hf_path(entry)] == f"Bearer {TOKEN}"
        assert dict(mirror.state.seen)["/delivery/blob"] == "", \
            "the credential followed a redirect off the host we named"
        assert one.todo.items[0].destination.read_bytes() == PAYLOAD
        assert done.landed == (ADAPTER,)

    def test_no_sentence_anywhere_carries_the_token(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        entry = hf_entry(token_env="HUGGINGFACE_TOKEN")
        one = stocked(tmp_path, monkeypatch, host, entry=entry,
                      settings={"HUGGINGFACE_TOKEN": TOKEN},
                      listed_after=LISTED_AFTER)
        recorder = Recorder()
        done = comfy_setup.close(one.todo, one.settings, progress=recorder)
        spoken = " ".join([
            one.todo.sentence, one.todo.cost_sentence, done.sentence,
            *recorder.said,
            *(word for gap in done.still_missing for word in gap.fix),
            *(gap.why for gap in one.todo.by_hand),
        ])
        assert TOKEN not in spoken

    def test_this_module_names_no_download_host_of_its_own(self) -> None:
        """"""
        source = Path(comfy_setup.__file__).read_text(encoding="utf-8")
        for address in fetch.HOST_ADDRESS.values():
            assert address not in source

class TestOneOfEachAndNoSecondOpinion:
    def test_the_folder_table_agrees_with_the_fetchers(self) -> None:
        """"""
        assert set(comfy_setup.FOLDERS.values()) == \
            {f"models/{leaf}" for leaf in fetch.LANDS_IN.values()}

    def test_every_loader_this_module_names_is_one_the_fetcher_asks(self) -> None:
        asked = {pair for pairs in fetch.LOADERS.values() for pair in pairs}
        for pair in comfy_setup.FOLDERS:
            assert pair in asked, f"{pair} is unknown to fetch.LOADERS"

    def test_a_size_reads_the_same_in_both_modules(self) -> None:
        """"""
        for count in (0, 999, 1000, 1_048_576, 469_291_992, 13_000_000_000):
            assert comfy_setup._bytes_words(count) == fetch._human(count)

    def test_this_module_carries_no_downloader(self) -> None:
        """"""
        source = Path(comfy_setup.__file__).read_text(encoding="utf-8")
        for banned in ("urllib", "hashlib", "iter_bytes", "os.replace",
                       "follow_redirects", "http.stream"):
            assert banned not in source, f"{banned} belongs in fetch.py"

    def test_the_only_address_this_module_opens_is_the_renderers(self) -> None:
        """"""
        source = Path(comfy_setup.__file__).read_text(encoding="utf-8")
        assert source.count("httpx.Client(") == 1
        assert source.count("/object_info\")") == 1

class TestOneReadOfTheRenderer:
    def test_the_survey_carries_the_document_the_proof_is_made_of(
            self, bank) -> None:
        """"""
        offer = offered()
        found = survey_of(offer, bank)
        assert found.offered is offer
        assert comfy_setup.prove_root({}, found.offered).refusal

    def test_a_caller_holding_the_document_opens_no_socket(
            self, tmp_path, monkeypatch, host) -> None:
        point_at(monkeypatch, host)
        small_shipped(monkeypatch)
        bank_path = write_bank(tmp_path, recipe(id="one"))
        setting = {"COMFY_URL": host.url,
                   "COMFY_MODELS_DIR": str(models_dir(tmp_path))}

        ruling = comfy_setup.decide(setting, object_info=renderer_doc(unets=()),
                                    bank=bank_path, packs=[])
        assert host.paths() == [], "it was handed the document and asked anyway"
        assert ruling.survey.measured
        assert ruling.root.proven
        assert [item.name for item in ruling.plan.items] == [BASE]

    def test_deciding_for_itself_reads_the_renderer_exactly_once(
            self, tmp_path, monkeypatch, host) -> None:
        point_at(monkeypatch, host)
        small_shipped(monkeypatch)
        host.state.object_info = renderer_doc(unets=())
        bank_path = write_bank(tmp_path, recipe(id="one"))
        setting = {"COMFY_URL": host.url,
                   "COMFY_MODELS_DIR": str(models_dir(tmp_path))}

        ruling = comfy_setup.decide(setting, bank=bank_path, packs=[])
        assert host.paths().count("/object_info") == 1
        assert ruling.plan.items

    def test_a_renderer_that_will_not_answer_is_a_decision_not_a_crash(
            self) -> None:
        ruling = comfy_setup.decide({"COMFY_URL": "http://127.0.0.1:1"})
        assert not ruling.survey.measured
        assert ruling.survey.refusal
        assert not ruling.root.proven
        assert ruling.plan.empty
        assert comfy_setup.rows(ruling.survey)[0].status == comfy_setup.NOTE

    def test_an_open_renderer_is_a_note_on_the_screen_that_can_fix_it(
            self) -> None:
        """"""
        said = comfy_setup.exposure(
            {"COMFY_URL": "https://example-8188.renderer.invalid"})
        assert comfy_setup.TOKEN_KEY in said
        assert "read and write" in said

    def test_a_renderer_on_this_machine_is_nobodys_business(self) -> None:
        assert comfy_setup.exposure({}) == ""
        assert comfy_setup.exposure({"COMFY_URL": "http://localhost:8188"}) == ""

    def test_a_password_that_is_set_settles_it(self) -> None:
        assert comfy_setup.exposure({
            "COMFY_URL": "https://example-8188.renderer.invalid",
            "COMFY_TOKEN": "a-password"}) == ""

    def test_the_note_reaches_the_decision(self, tmp_path) -> None:
        bank_path = write_bank(tmp_path, recipe(id="one"))
        ruling = comfy_setup.decide(
            {"COMFY_URL": "https://example-8188.renderer.invalid"},
            object_info=renderer_doc(), bank=bank_path, packs=[])
        assert any(comfy_setup.TOKEN_KEY in note for note in ruling.notes)

class TestTheRendererHasTheLastWord:
    def test_bytes_on_disk_the_renderer_does_not_list_are_not_landed(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        done = comfy_setup.close(one.todo, one.settings)
        assert one.todo.items[0].destination.read_bytes() == PAYLOAD
        assert done.landed == ()
        assert done.unnoticed == (ADAPTER,)
        assert "Restart ComfyUI" in done.sentence
        assert not done.complete

    def test_a_renderer_that_stops_answering_is_never_read_as_success(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host)
        host.state.object_info_status = 503
        done = comfy_setup.close(one.todo, one.settings)
        assert done.landed == ()
        assert done.unnoticed == (ADAPTER,)
        assert not done.complete

        assert "stopped answering" in done.sentence
        assert "Restart ComfyUI" not in done.sentence

    def test_a_dead_renderer_and_a_failed_download_is_never_complete(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        host.state.bodies[hf_path(one.entry)] = (404, "text/plain", b"gone")
        host.state.object_info_status = 503

        done = comfy_setup.close(one.todo, one.settings)

        assert not done.complete
        assert done.landed == ()
        assert done.unnoticed == ()
        assert [gap.want.value for gap in done.still_missing] == [ADAPTER]
        assert "404" in " ".join(done.still_missing[0].fix)
        assert done.sentence != "Nothing changed."
        json.dumps(dict(done))

    def test_the_verification_really_re_asks_the_renderer(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        comfy_setup.close(one.todo, one.settings)
        assert host.paths().count("/object_info") == 1

    def test_the_right_bytes_land_and_the_renderer_confirms_them(
            self, tmp_path, monkeypatch, host) -> None:
        entry = hf_entry(sha=hashlib.sha256(PAYLOAD).hexdigest())
        one = stocked(tmp_path, monkeypatch, host, entry=entry,
                      listed_after=LISTED_AFTER)
        done = comfy_setup.close(one.todo, one.settings)
        assert one.todo.items[0].destination.read_bytes() == PAYLOAD
        assert done.landed == (ADAPTER,)
        assert done.complete
        assert done.bytes_moved == len(PAYLOAD)

    def test_the_report_is_something_a_job_can_store(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        done = comfy_setup.close(one.todo, one.settings)
        stored = dict(done)
        assert stored["complete"] is True
        assert stored["landed"] == [ADAPTER]
        json.dumps(stored)

class TestWhatArrivesIsWhatWasAskedFor:
    def test_a_web_page_never_lands_under_a_model_name(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        host.state.bodies[hf_path(one.entry)] = (
            200, "text/html; charset=utf-8", b"<html>please sign in</html>")

        done = comfy_setup.close(one.todo, one.settings)
        target = one.todo.items[0].destination
        assert not target.exists()
        assert not (target.parent / f"{target.name}{fetch.PART_SUFFIX}").exists()
        assert "web page" in " ".join(done.still_missing[0].fix)

    def test_a_placeholder_never_lands_under_a_model_name(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        host.state.bodies[hf_path(one.entry)] = (
            200, "application/octet-stream", b"x" * 1024)

        done = comfy_setup.close(one.todo, one.settings)
        assert not one.todo.items[0].destination.exists()
        assert "placeholder" in " ".join(done.still_missing[0].fix)

    def test_bytes_that_do_not_match_the_digest_never_land(
            self, tmp_path, monkeypatch, host) -> None:
        entry = hf_entry(sha=hashlib.sha256(b"something else").hexdigest())
        one = stocked(tmp_path, monkeypatch, host, entry=entry)
        done = comfy_setup.close(one.todo, one.settings)
        assert not one.todo.items[0].destination.exists()
        assert "digest" in " ".join(done.still_missing[0].fix)

    def test_a_throttle_is_retried_rather_than_called_a_missing_model(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        path = hf_path(one.entry)
        host.state.once[path] = (429, "text/plain", b"slow down")

        recorder = Recorder()
        done = comfy_setup.close(one.todo, one.settings, progress=recorder)

        assert host.paths().count(path) == 2, "it should have tried twice"
        assert one.todo.items[0].destination.read_bytes() == PAYLOAD
        assert done.landed == (ADAPTER,)
        assert any("trying again" in said for said in recorder.said)

    def test_a_refusal_that_will_not_change_is_not_retried(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        host.state.bodies[hf_path(one.entry)] = (404, "text/plain", b"gone")

        comfy_setup.close(one.todo, one.settings)
        assert host.paths().count(hf_path(one.entry)) == 1

class TestRunningItAgainIsSafeAndCheap:
    def test_a_second_run_downloads_nothing(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        comfy_setup.close(one.todo, one.settings)
        before = host.paths().count(hf_path(one.entry))
        assert before == 1

        done = comfy_setup.close(one.todo, one.settings)
        assert host.paths().count(hf_path(one.entry)) == before
        assert done.landed == (ADAPTER,)
        assert done.complete

    def test_a_file_already_in_place_is_never_overwritten(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        target = one.todo.items[0].destination
        theirs = PAYLOAD[:-1] + b"!"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(theirs)

        recorder = Recorder()
        comfy_setup.close(one.todo, one.settings, progress=recorder)
        assert target.read_bytes() == theirs
        assert hf_path(one.entry) not in host.paths()
        assert any("already in place" in said for said in recorder.said)

    def test_the_one_file_it_does_replace_is_announced_first(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        target = one.todo.items[0].destination
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * 200)

        recorder = Recorder()
        comfy_setup.close(one.todo, one.settings, progress=recorder)
        assert target.read_bytes() == PAYLOAD
        said = " ".join(recorder.said)
        assert "stub" in said and "replaces it" in said

    def test_a_wrong_file_that_appears_after_the_plan_is_not_called_arrived(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        entry = {"source": "huggingface", "repo": "Example-Org/example-pack",
                 "revision": "main", "file": ADAPTER, "dest": "models/loras",
                 "sha256": hashlib.sha256(PAYLOAD).hexdigest()}
        one = stocked(tmp_path, monkeypatch, host, entry=entry,
                      listed_after=LISTED_AFTER)
        assert one.todo.items, "a source with a digest and no size is fetchable"
        target = one.todo.items[0].destination
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"<html>please sign in</html>" * 80_000)

        recorder = Recorder()
        done = comfy_setup.close(one.todo, one.settings, progress=recorder)

        assert target.read_bytes() == PAYLOAD
        assert done.landed == (ADAPTER,)
        assert any("replaces it" in said for said in recorder.said), \
            "a file that vanishes under an operator has to be announced"

    def test_a_stop_button_survives_a_host_that_asks_for_a_retry(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        host.state.once[hf_path(one.entry)] = (429, "text/plain", b"slow down")

        done = comfy_setup.close(one.todo, one.settings,
                                 should_stop=lambda: False)

        assert host.paths().count(hf_path(one.entry)) == 2
        assert done.landed == (ADAPTER,)
        assert done.complete

    def test_a_stop_pressed_while_a_retry_waits_is_acted_on_at_once(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        host.state.once[hf_path(one.entry)] = (429, "text/plain", b"slow down")

        monkeypatch.setattr(fetch, "BACKOFF_SECONDS", 5)
        asked = {"times": 0}

        def stop_once_the_host_has_balked() -> bool:
            asked["times"] += 1
            return asked["times"] > 1

        began = time.monotonic()
        done = comfy_setup.close(one.todo, one.settings,
                                 should_stop=stop_once_the_host_has_balked)
        took = time.monotonic() - began

        assert done.stopped
        assert took < 2, "the backoff was slept through instead of waited on"
        assert not one.todo.items[0].destination.exists()
        assert "Stopped" in done.sentence

    def test_a_file_on_disk_the_renderer_cannot_see_is_not_fetched_again(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        point_at(monkeypatch, host)
        small_shipped(monkeypatch)
        bank_path = write_bank(tmp_path, recipe(id="one"))
        root = models_dir(tmp_path)
        (root / "diffusion_models").mkdir()
        (root / "diffusion_models" / BASE).write_bytes(PAYLOAD)
        setting = {"COMFY_MODELS_DIR": str(root)}

        offer = offered(unets=())
        loaded = recipes.load(bank=bank_path, packs=[])
        found = comfy_setup.survey_from(
            offer, loaded, url="http://renderer.invalid",
            catalogue=fetch.catalogue(bank=bank_path, packs=[]))
        todo = comfy_setup.plan(found, comfy_setup.prove_root(setting, offer),
                                setting, bank=bank_path, packs=[])

        assert todo.items == ()
        waiting = next(gap for gap in todo.by_hand if gap.want.value == BASE)
        assert "already on the disk" in waiting.why
        assert "restarted" in waiting.remedy

    def test_a_failed_download_leaves_nothing_a_loader_would_find(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host)
        host.state.bodies[hf_path(one.entry)] = (404, "text/plain", b"gone")
        comfy_setup.close(one.todo, one.settings)
        assert not one.todo.items[0].destination.exists()

    def test_the_operator_can_stop_it(self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host)
        done = comfy_setup.close(one.todo, one.settings,
                                 should_stop=lambda: True)
        assert done.stopped
        assert hf_path(one.entry) not in host.paths()
        assert "Stopped" in done.sentence
        assert not one.todo.items[0].destination.exists()
        assert "stopped before it reached this one" in \
            " ".join(done.still_missing[0].fix)

    def test_a_killed_run_continues_from_where_it_stopped(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        monkeypatch.setattr(fetch, "CHUNK_BYTES", 1024)
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        target = one.todo.items[0].destination
        part = target.with_name(target.name + fetch.PART_SUFFIX)

        chunks = {"seen": 0}

        def after_a_while() -> bool:
            chunks["seen"] += 1
            return chunks["seen"] > 100

        stopped = comfy_setup.close(one.todo, one.settings,
                                    should_stop=after_a_while)
        assert stopped.stopped
        assert not target.exists(), "an unfinished file must not be loadable"
        held = part.stat().st_size
        assert 0 < held < len(PAYLOAD), "the partial has to survive the kill"

        done = comfy_setup.close(one.todo, one.settings)
        assert target.read_bytes() == PAYLOAD
        assert done.landed == (ADAPTER,)
        assert not part.exists()
        assert host.state.ranges == [f"bytes={held}-"], \
            "the second run asked for the rest rather than the whole file"

    def test_progress_is_a_sentence_and_never_a_log_line(
            self, tmp_path, monkeypatch, host) -> None:
        monkeypatch.setattr(fetch, "CHUNK_BYTES", 1024)
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        recorder = Recorder()
        comfy_setup.close(one.todo, one.settings, progress=recorder)

        assert recorder.steps == comfy_setup.steps_for(one.todo)
        assert any(sentence.startswith("Fetching ")
                   for sentence in recorder.said)
        assert any("MB of" in sentence for sentence in recorder.said)
        for sentence in recorder.said:
            assert "Traceback" not in sentence
            assert "http://" not in sentence
            assert not sentence.startswith("[")

    def test_every_file_the_plan_named_counts_as_a_step_whatever_happened(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host)
        host.state.bodies[hf_path(one.entry)] = (404, "text/plain", b"gone")
        recorder = Recorder()
        comfy_setup.close(one.todo, one.settings, progress=recorder)
        assert recorder.steps == comfy_setup.steps_for(one.todo)

    def test_the_job_reporter_this_expects_is_the_one_the_server_hands_it(
            self) -> None:
        """"""
        progress = jobs.Progress("comfy_setup", 3)
        assert callable(progress.say) and callable(progress.finished_step)
        comfy_setup._sayer(progress)("still going")
        comfy_setup._step(progress)

    def test_nothing_read_only_ever_writes_or_fetches(
            self, tmp_path, monkeypatch, host) -> None:
        """"""
        one = stocked(tmp_path, monkeypatch, host, listed_after=LISTED_AFTER)
        assert hf_path(one.entry) not in host.paths()
        assert not one.todo.items[0].into.exists(), \
            "planning must not create the directory it plans to write into"

    def test_closing_an_empty_plan_does_nothing_at_all(
            self, tmp_path, monkeypatch, host) -> None:
        one = stocked(tmp_path, monkeypatch, host,
                      entry=hf_entry("something_else.safetensors"))
        done = comfy_setup.close(one.todo, {"COMFY_URL": host.url})
        assert done.sentence == "There was nothing to fetch."
        assert host.paths() == []
