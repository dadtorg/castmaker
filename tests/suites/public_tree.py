""""""
from __future__ import annotations

import json
from pathlib import Path

from tools.public_release.export import export_tree

ROOT = Path(__file__).resolve().parents[2]

def _theme_dirs(packages_root: Path) -> set[str]:
    return {
        child.name
        for child in packages_root.iterdir()
        if child.is_dir() and (child / 'genre.json').is_file()
    }

def test_packages_ships_exactly_one_theme_and_it_is_rpg():
    packages_root = ROOT / 'packages'
    assert _theme_dirs(packages_root) == {'rpg'}
    assert not (packages_root / 'locales' / 'genre.json').exists()

def test_shipped_pack_capabilities_never_declare_the_excluded_axes():
    for genre_path in sorted((ROOT / 'packages').glob('*/genre.json')):
        capabilities = json.loads(genre_path.read_text()).get('capabilities', {})
        assert capabilities.get('extended_framing') is not True, genre_path
        assert capabilities.get('motion') is not True, genre_path

def _planted_source(tmp_path):
    source = tmp_path / 'source'
    (source / 'packages' / 'rpg').mkdir(parents=True)
    (source / 'packages' / 'rpg' / 'genre.json').write_text(json.dumps({'id': 'rpg', 'capabilities': {}}))

    nested_private = source / 'packages' / 'private' / 'themes' / 'x'
    nested_private.mkdir(parents=True)
    (nested_private / 'genre.json').write_text(json.dumps({'id': 'PLANTED-NESTED-PRIVATE-MARKER'}))

    top_level_private = source / 'private' / 'themes' / 'y'
    top_level_private.mkdir(parents=True)
    (top_level_private / 'genre.json').write_text(json.dumps({'id': 'PLANTED-TOP-LEVEL-PRIVATE-MARKER'}))
    
    packs = source / 'farm' / 'packs'
    packs.mkdir(parents=True)
    (packs / 'x.local.json').write_text(json.dumps({'id': 'PLANTED-LOCAL-PACK-MARKER'}))
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({
        'roots': ['packages', 'farm'],
        'suffixes': ['.json'],
        'files': [],
        'required': ['packages/rpg/genre.json'],
        'excluded_parts': ['private'],
        'templates': {},
    }))
    return source, policy

def test_exporter_never_ships_private_dirs_or_local_packs(tmp_path):
    source, policy = _planted_source(tmp_path)
    destination = tmp_path / 'out'
    report = export_tree(source, destination, policy_path=policy)
    assert report['status'] == 'source-scan-passed'
    exported_paths = {entry['path'] for entry in report['files']}
    assert exported_paths == {'packages/rpg/genre.json'}
    assert not (destination / 'packages' / 'private').exists()
    assert not (destination / 'private').exists()
    assert not (destination / 'farm' / 'packs' / 'x.local.json').exists()

    for planted_marker in ('PLANTED-NESTED-PRIVATE-MARKER', 'PLANTED-TOP-LEVEL-PRIVATE-MARKER', 'PLANTED-LOCAL-PACK-MARKER'):
        for exported_file in destination.rglob('*'):
            if exported_file.is_file():
                assert planted_marker not in exported_file.read_text(errors='ignore')
        assert planted_marker not in json.dumps(report)
