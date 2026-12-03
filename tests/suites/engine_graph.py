""""""
from pathlib import Path
import hashlib
import json
import pytest
CASES = [{"recipe_id": "rpgv7.3", "width": 1184, "height": 2112, "negative": "", "sha256": "6021f46f7225061cd8790c0117200314a3afddbf08968b29a38b36acc7e76101"}, {"recipe_id": "rpgv7.3", "width": 1184, "height": 2112, "negative": "duplicate figures, border", "sha256": "6021f46f7225061cd8790c0117200314a3afddbf08968b29a38b36acc7e76101"}, {"recipe_id": "rpgv7.3", "width": 2112, "height": 1184, "negative": "", "sha256": "3d8d03d76f0f24151ad460031e132a00b9c784f1b0480e3ebb4c3d0b4872706d"}, {"recipe_id": "rpgv7.3", "width": 2112, "height": 1184, "negative": "duplicate figures, border", "sha256": "3d8d03d76f0f24151ad460031e132a00b9c784f1b0480e3ebb4c3d0b4872706d"}, {"recipe_id": "rpgv7.3-wide", "width": 1184, "height": 2112, "negative": "", "sha256": "d7ed46869684d2eb79665875e3eacdff326bcd53091defd84333912a661c1216"}, {"recipe_id": "rpgv7.3-wide", "width": 1184, "height": 2112, "negative": "duplicate figures, border", "sha256": "d7ed46869684d2eb79665875e3eacdff326bcd53091defd84333912a661c1216"}, {"recipe_id": "rpgv7.3-wide", "width": 2112, "height": 1184, "negative": "", "sha256": "b645fb9d7932100b27cbdee6fc309579effbe4cb5345f0a7c8518d9f93ff85e9"}, {"recipe_id": "rpgv7.3-wide", "width": 2112, "height": 1184, "negative": "duplicate figures, border", "sha256": "b645fb9d7932100b27cbdee6fc309579effbe4cb5345f0a7c8518d9f93ff85e9"}, {"recipe_id": "rpgv7.2", "width": 1184, "height": 2112, "negative": "", "sha256": "0705609ed009f6ef92213f8ba75be05003559ad6cffabb50dd2ae18c17e4e626"}, {"recipe_id": "rpgv7.2", "width": 1184, "height": 2112, "negative": "duplicate figures, border", "sha256": "0705609ed009f6ef92213f8ba75be05003559ad6cffabb50dd2ae18c17e4e626"}, {"recipe_id": "rpgv7.2", "width": 2112, "height": 1184, "negative": "", "sha256": "0c8d3670f2e01857acabed4f8f769e29371f5758fa1f4e464a5e0420a2bb4932"}, {"recipe_id": "rpgv7.2", "width": 2112, "height": 1184, "negative": "duplicate figures, border", "sha256": "0c8d3670f2e01857acabed4f8f769e29371f5758fa1f4e464a5e0420a2bb4932"}, {"recipe_id": "rpgv7.2-wide", "width": 1184, "height": 2112, "negative": "", "sha256": "cfc016fc1aa8a62da33d8dc13bae8542a9bfd355768d0378a0da3404d36a56d8"}, {"recipe_id": "rpgv7.2-wide", "width": 1184, "height": 2112, "negative": "duplicate figures, border", "sha256": "cfc016fc1aa8a62da33d8dc13bae8542a9bfd355768d0378a0da3404d36a56d8"}, {"recipe_id": "rpgv7.2-wide", "width": 2112, "height": 1184, "negative": "", "sha256": "00f6e2d94eb0f88bed9f089011921bed34ca7b72f69bde9600730af3001dcb3d"}, {"recipe_id": "rpgv7.2-wide", "width": 2112, "height": 1184, "negative": "duplicate figures, border", "sha256": "00f6e2d94eb0f88bed9f089011921bed34ca7b72f69bde9600730af3001dcb3d"}]

@pytest.mark.parametrize('case', CASES, ids=lambda c: f"{c['recipe_id']}-{c['width']}-{bool(c['negative'])}")
def test_shipped_workflow_matches_verified_contract(case, tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.rendering import build_workflow
    from engine.rendering.recipes import get_recipe
    graph = build_workflow(prompt='A knight carries a shield beside an ancient gate.', negative=case['negative'], recipe=get_recipe(None, case['recipe_id']), seed=42, width=case['width'], height=case['height'])
    raw = json.dumps(graph, sort_keys=True, separators=(',', ':')).encode()
    assert hashlib.sha256(raw).hexdigest() == case['sha256']
    assert not list(tmp_path.iterdir())

def test_installation_inventory_covers_all_shipped_nodes_and_models(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.rendering.requirements import rpg_requirements
    inventory = rpg_requirements()
    assert 'Krea2PromptWeight' in inventory['nodes']
    assert len(inventory['models']['LoraLoaderModelOnly']['lora_name']) == 2
    assert inventory['models']['UNETLoader']['unet_name'] == ['krea2_turbo_fp8_scaled.safetensors']
    assert not list(tmp_path.iterdir())

def test_configure_is_explicit_and_does_not_materialize_paths(tmp_path):
    import engine
    data = tmp_path / 'new-library'
    packages = tmp_path / 'new-packages'
    settings = engine.configure(data_dir=data, packages_dir=packages, writer_key='synthetic-key')
    assert settings.data_dir == data
    assert 'synthetic-key' not in repr(settings)
    assert not data.exists() and (not packages.exists())
    with pytest.raises(ValueError, match='absolute'):
        engine.configure(data_dir='relative', packages_dir=packages)

def test_workflow_contract_rejects_missing_inputs_bad_choices_and_bounds(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.rendering.validate import workflow_problems
    graph = {'1': {'class_type': 'Sampler', 'inputs': {'steps': 12, 'sampler': 'euler'}}}
    spec = {'Sampler': {'input': {'required': {'steps': ['INT', {'min': 1, 'max': 20}], 'sampler': [['euler', 'heun']]}}}}
    assert workflow_problems(graph, spec) == []
    spec['Sampler']['input']['required']['steps'][1]['max'] = 8
    spec['Sampler']['input']['required']['sampler'][0] = ['heun']
    spec['Sampler']['input']['required']['seed'] = ['INT', {}]
    faults = workflow_problems(graph, spec)
    assert any(('missing required' in fault for fault in faults))
    assert any(('not one of' in fault for fault in faults))
    assert any(('outside' in fault for fault in faults))

def test_rpg_contract_checks_missing_weighting_node(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.rendering.requirements import rpg_problems
    problems = rpg_problems({})
    assert any(('Krea2PromptWeight' in problem for problem in problems))
    assert any(('1184×2112' in problem for problem in problems))
    assert any(('2112×1184' in problem for problem in problems))

def test_a_scheduled_adapter_builds_samplers_comfyui_accepts(tmp_path):
    """"""
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.rendering import build_workflow
    recipe = {'id': 'scheduled', 'engine': 'ksampler', 'steps': 8, 'cfg': 1.0, 'sampler': 'euler', 'scheduler': 'simple',
              'denoise': 1.0, 'loras': [['a.safetensors', 0.8], ['b.safetensors', 0.8]],
              'lora_schedule': {'lora': 'b.safetensors', 'early': 1.0, 'late': 0.6, 'switch_at': 4}}
    graph = build_workflow(prompt='A subject beside a stone arch.', negative='', recipe=recipe, seed=7, width=1184, height=2112)
    samplers = [node for node in graph.values() if node['class_type'] == 'KSamplerAdvanced']
    assert len(samplers) == 2
    for node in samplers:
        assert node['inputs']['noise_seed'] == 7

def test_readiness_leaves_out_only_the_seed_comfyui_drops_from_an_advanced_sampler():
    from engine.rendering.requirements import readiness_problems
    info = {'KSamplerAdvanced': {'input': {'required': {'noise_seed': ['INT', {}]}, 'optional': {}}}}
    sent = {'1': {'class_type': 'KSamplerAdvanced', 'inputs': {'noise_seed': 7, 'seed': 7}}}
    assert readiness_problems(sent, info) == []
    sent['1']['inputs']['sead'] = 7
    assert readiness_problems(sent, info) == ["node 1 (KSamplerAdvanced): unknown input 'sead'"]
    assert sent['1']['inputs']['seed'] == 7
