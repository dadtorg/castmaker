""""""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
import urllib.request

import pytest

from installer import themes
from harness.themes import clone_rpg
from server import theme_readiness
from suites.theme_installation import bundle, save, seal

def workflows(source):
    from engine.rendering.graph import build_workflow
    from engine.rendering.durable import recovery_workflow
    recipes = json.loads((source / 'recipes.json').read_text())['recipes']
    return [recovery_workflow(build_workflow('A subject beside a stone arch.', negative='',
                                             recipe=recipe, seed=1, width=w, height=h), 'fixture')[0]
            for recipe in recipes for w, h in theme_readiness.SIZES]

def node_contract(graphs):
    """"""
    nodes = {}
    for graph in graphs:
        for node in graph.values():
            optional = nodes.setdefault(node['class_type'], {'input': {'optional': {}}})['input']['optional']
            for name, value in node.get('inputs', {}).items():
                if isinstance(value, list):
                    optional[name] = ['ANY']
                elif isinstance(value, str) and name not in ('text','filename_prefix'):
                    choices = optional.setdefault(name, [[]])[0]
                    if value not in choices:
                        choices.append(value)
                else:
                    optional[name] = ['ANY']
    return nodes

def forbid_network(*args, **kwargs):
    raise AssertionError('Inventory must never make a provider request')

def test_complete_inventory_is_read_only_and_checks_recovery(bundle, monkeypatch):
    source, data = bundle
    digest = seal(source)
    themes.install_bundle(source, data, digest)
    nodes = node_contract(workflows(source))
    original = copy.deepcopy(nodes)
    before = {p: p.read_bytes() for p in data.rglob('*') if p.is_file()}
    monkeypatch.setattr(urllib.request, 'urlopen', forbid_network)
    result = theme_readiness.inventory(data, nodes)
    assert result['example']['status'] == 'ready'
    assert set(result['example']) == {'digest','status','message'}
    assert theme_readiness.current_identities(data) == {'example':digest}
    assert nodes == original
    assert before == {p: p.read_bytes() for p in data.rglob('*') if p.is_file()}
    nodes.pop('SaveImage')
    assert theme_readiness.inventory(data, nodes)['example']['status'] == 'needs_attention'

def test_themes_are_independent_and_renderer_secrets_are_not_echoed(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    second = source.parent / 'second'

    def resample(data_):
        for recipe in data_['recipes']:
            recipe['sampler'] = 'synthetic-new-sampler'
    clone_rpg(second, 'second', edit_recipes=resample)
    themes.install_bundle(second, data, seal(second))
    nodes = node_contract(workflows(source))
    for spec in nodes.values():
        for declaration in spec['input']['optional'].values():
            if declaration and isinstance(declaration[0], list):
                declaration[0].append('PRIVATE_TOKEN_SECRET /home/user/model.bin https://private-host.test')
    result = theme_readiness.inventory(data, nodes)
    assert result['example']['status'] == 'ready'
    assert result['second']['status'] == 'needs_attention'
    assert 'rpg' not in result
    wire = json.dumps(result)
    assert all(value not in wire for value in ('PRIVATE_TOKEN','/home/user/model.bin','private-host'))

def test_landscape_variant_is_actually_checked(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    graphs = workflows(source)
    nodes = node_contract(graphs)
    
    for spec in nodes.values():
        optional = spec['input']['optional']
        if 'width' in optional:
            optional['width'] = ['INT', {'min':1,'max':1500}]
    assert theme_readiness.inventory(data, nodes)['example']['status'] == 'needs_attention'

def test_modified_release_or_registry_never_looks_empty(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    root = themes.package_roots(data)[0]
    (root / 'example' / 'recipes.json').write_text('{}')
    for function in (theme_readiness.current_identities, lambda path: theme_readiness.inventory(path, {})):
        with pytest.raises(themes.ThemeError):
            function(data)
    registry = data / 'readiness/themes.json'
    registry.write_text('{"schema":1,"themes":{"../../outside":{"digest":"bad"}}}')
    with pytest.raises(themes.ThemeError):
        theme_readiness.current_identities(data)

def test_invalid_node_contract_reports_attention_and_empty_registry_is_empty(bundle):
    source, data = bundle
    assert theme_readiness.inventory(data, {}) == {}
    themes.install_bundle(source, data, seal(source))
    assert theme_readiness.inventory(data, None)['example']['status'] == 'needs_attention'
    assert theme_readiness.inventory(data, {'Krea2ModelLoader': 'malformed'})['example']['status'] == 'needs_attention'

def test_missing_model_and_release_change_invalidate_prior_observation(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    identities = theme_readiness.current_identities(data)
    nodes = node_contract(workflows(source))
    removed = False
    for spec in nodes.values():
        for name, declaration in spec['input']['optional'].items():
            if name in ('lora_name', 'unet_name', 'clip_name') and isinstance(declaration[0], list):
                declaration[0].clear()
                removed = True
    assert removed
    assert theme_readiness.inventory(data, nodes)['example']['status'] == 'needs_attention'
    genre = json.loads((source / 'genre.json').read_text())
    genre['identity']['label'] += ' Two'
    save(source / 'genre.json', genre)
    themes.install_bundle(source, data, seal(source))
    assert theme_readiness.current_identities(data) != identities
