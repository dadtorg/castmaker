""""""
from pathlib import Path
import hashlib
import pytest

CASES = [{"kind": "beat_remix", "context": 0, "sha256": "982cfb8ebbccd01b094ccc2e43770b5f97c1a7116bef8692beb5c1b852b7a7c0"}, {"kind": "beat_remix", "context": 1, "sha256": "982cfb8ebbccd01b094ccc2e43770b5f97c1a7116bef8692beb5c1b852b7a7c0"}, {"kind": "beat_remix", "context": 2, "sha256": "982cfb8ebbccd01b094ccc2e43770b5f97c1a7116bef8692beb5c1b852b7a7c0"}, {"kind": "card_fields", "context": 0, "sha256": "b21a752cc07a3dd58993f76a5d2941170d5a1ffb19eb20b8c83c741322d2fc03"}, {"kind": "card_fields", "context": 1, "sha256": "b21a752cc07a3dd58993f76a5d2941170d5a1ffb19eb20b8c83c741322d2fc03"}, {"kind": "card_fields", "context": 2, "sha256": "b21a752cc07a3dd58993f76a5d2941170d5a1ffb19eb20b8c83c741322d2fc03"}, {"kind": "card_person", "context": 0, "sha256": "e3d187f5ec8e2229cd5b4dcae4af047e192ddfec2887a5941d67105fc928547a"}, {"kind": "card_person", "context": 1, "sha256": "e3d187f5ec8e2229cd5b4dcae4af047e192ddfec2887a5941d67105fc928547a"}, {"kind": "card_person", "context": 2, "sha256": "e3d187f5ec8e2229cd5b4dcae4af047e192ddfec2887a5941d67105fc928547a"}, {"kind": "card_prompt", "context": 0, "sha256": "3ce002933cee942105ce50c2375cb5479ea7ba2bf98a4c7b07fcd26e1743050f"}, {"kind": "card_prompt", "context": 1, "sha256": "3ce002933cee942105ce50c2375cb5479ea7ba2bf98a4c7b07fcd26e1743050f"}, {"kind": "card_prompt", "context": 2, "sha256": "06d88e1d436316999eb6f115598ac9a39e9d0a056ada669032babb2f11c84d2a"}, {"kind": "card_styling", "context": 0, "sha256": "c184b1e53bfcf91795e8ef9d4efb2bb3a3a288f557ce00badb854e0d6f29340c"}, {"kind": "card_styling", "context": 1, "sha256": "c184b1e53bfcf91795e8ef9d4efb2bb3a3a288f557ce00badb854e0d6f29340c"}, {"kind": "card_styling", "context": 2, "sha256": "c184b1e53bfcf91795e8ef9d4efb2bb3a3a288f557ce00badb854e0d6f29340c"}, {"kind": "image_prompt", "context": 0, "sha256": "53fabd8cbd9983a5f461b1bed710230ab2d57c9cab2f6467395d81eac8430a53"}, {"kind": "image_prompt", "context": 1, "sha256": "5e7d30681b0571e86ac954b7e974c7a13365ec3acbec70830e10e4012c4aad80"}, {"kind": "image_prompt", "context": 2, "sha256": "312dc161fad9c0ffd7234409e565d73d5a79224847dc017e2a91b9a06265e19b"}, {"kind": "image_revise", "context": 0, "sha256": "de44094b8ea7623ef4cdba0b42b0eacdaf396c1e1b6fbf3353f296f0fc1e3606"}, {"kind": "image_revise", "context": 1, "sha256": "de44094b8ea7623ef4cdba0b42b0eacdaf396c1e1b6fbf3353f296f0fc1e3606"}, {"kind": "image_revise", "context": 2, "sha256": "de44094b8ea7623ef4cdba0b42b0eacdaf396c1e1b6fbf3353f296f0fc1e3606"}, {"kind": "key_art_frame", "context": 0, "sha256": "2840cf4ff184d7ee33c8f70f98374e2607dbf8fd61c461755807dd9f1f02b83d"}, {"kind": "key_art_frame", "context": 1, "sha256": "2840cf4ff184d7ee33c8f70f98374e2607dbf8fd61c461755807dd9f1f02b83d"}, {"kind": "key_art_frame", "context": 2, "sha256": "5114c10507e368665b5c9edc47baa8a924b8ee94357c0593846968e40d26d764"}, {"kind": "location_description", "context": 0, "sha256": "f246a4ad160fc5983879902fecd242c90ae51ee5bde7e9653c125c70735ccad4"}, {"kind": "location_description", "context": 1, "sha256": "f246a4ad160fc5983879902fecd242c90ae51ee5bde7e9653c125c70735ccad4"}, {"kind": "location_description", "context": 2, "sha256": "f246a4ad160fc5983879902fecd242c90ae51ee5bde7e9653c125c70735ccad4"}, {"kind": "outfit_fields", "context": 0, "sha256": "dde7c8e7e80bb4c29c1b9f59064a471cc1fbf39372af9f7f8d0464a9cdb8f051"}, {"kind": "outfit_fields", "context": 1, "sha256": "dde7c8e7e80bb4c29c1b9f59064a471cc1fbf39372af9f7f8d0464a9cdb8f051"}, {"kind": "outfit_fields", "context": 2, "sha256": "dde7c8e7e80bb4c29c1b9f59064a471cc1fbf39372af9f7f8d0464a9cdb8f051"}, {"kind": "outfit_key_art", "context": 0, "sha256": "6624cfef9b36f8478482f387bb0be0361dbde7231583d44cbc13f59c22eb9fc9"}, {"kind": "outfit_key_art", "context": 1, "sha256": "6624cfef9b36f8478482f387bb0be0361dbde7231583d44cbc13f59c22eb9fc9"}, {"kind": "outfit_key_art", "context": 2, "sha256": "6624cfef9b36f8478482f387bb0be0361dbde7231583d44cbc13f59c22eb9fc9"}, {"kind": "outfit_prompt", "context": 0, "sha256": "2957f78791b0df79eed163df2d7041ecb3015435d66cd0c4f4af21b86951f18a"}, {"kind": "outfit_prompt", "context": 1, "sha256": "2957f78791b0df79eed163df2d7041ecb3015435d66cd0c4f4af21b86951f18a"}, {"kind": "outfit_prompt", "context": 2, "sha256": "45c8a6e7dab415a6beb44fda58423421a8a7ab97438aee78498c6854b3eb9a37"}, {"kind": "scene_beats", "context": 0, "sha256": "b5cec74ab8ee3cb5bf7bb67308a25efb75dd217fdb3123335edc727c635a54c3"}, {"kind": "scene_beats", "context": 1, "sha256": "b5cec74ab8ee3cb5bf7bb67308a25efb75dd217fdb3123335edc727c635a54c3"}, {"kind": "scene_beats", "context": 2, "sha256": "b5cec74ab8ee3cb5bf7bb67308a25efb75dd217fdb3123335edc727c635a54c3"}, {"kind": "scene_direction", "context": 0, "sha256": "e72fe1891ad2ce933c6e09a657a02abed190f63295c2a13395d174b9677c6019"}, {"kind": "scene_direction", "context": 1, "sha256": "e72fe1891ad2ce933c6e09a657a02abed190f63295c2a13395d174b9677c6019"}, {"kind": "scene_direction", "context": 2, "sha256": "e72fe1891ad2ce933c6e09a657a02abed190f63295c2a13395d174b9677c6019"}, {"kind": "set_plan", "context": 0, "sha256": "59260c9805df52c13ab0e746e4e9f330a450977ec3da8cc4689dd7c47dea3455"}, {"kind": "set_plan", "context": 1, "sha256": "59260c9805df52c13ab0e746e4e9f330a450977ec3da8cc4689dd7c47dea3455"}, {"kind": "set_plan", "context": 2, "sha256": "59260c9805df52c13ab0e746e4e9f330a450977ec3da8cc4689dd7c47dea3455"}]
CONTEXTS = [{'genre': 'rpg'}, {'genre': 'rpg', 'intensity': 2, 'subjects': [{'subject_noun': 'man', 'name': 'Synthetic Knight', 'age': 31}]}, {'genre': 'rpg', 'intensity': 4, 'freedom': True, 'subjects': [{'subject_noun': 'woman', 'name': 'Synthetic Ranger', 'age': 31}]}]

@pytest.mark.parametrize('case', CASES, ids=lambda c: f"{c['kind']}-{c['context']}")
def test_writer_composition_matches_verified_contract(case, tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    from engine.core.services import writer_prompts
    genres.load()
    text = writer_prompts.system_for(case['kind'], CONTEXTS[case['context']])
    assert hashlib.sha256(text.encode()).hexdigest() == case['sha256']
    assert not list(tmp_path.iterdir())

def test_authoring_templates_cannot_access_objects(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core.pack_authoring import _same_shape
    from engine.core.pack_contracts import PackContractError
    _same_shape('Meet {name}.', 'Hello {name}.', 'roster.opener')
    with pytest.raises(PackContractError):
        _same_shape('Meet {name.__class__}.', 'Hello {name}.', 'roster.opener')
    with pytest.raises(PackContractError):
        _same_shape('Meet {name!r}.', 'Hello {name}.', 'roster.opener')

def test_presentation_is_claimed_as_its_own_segment_on_the_shipped_rpg_pack(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()
    from engine.core.services import writer_prompts
    context = {'genre': 'rpg'}
    register = genres.pack('rpg')['presentation_register']
    assert register

    compiled = writer_prompts.system_for('image_prompt', context)
    assert register.splitlines()[0] in compiled
    blocks = writer_prompts.segments('image_prompt', context)
    assert sum(b['chars'] for b in blocks) == len(compiled)
    assert 'PRESENTATION' in {b['label'] for b in blocks}

    for kind in ('outfit_prompt', 'card_prompt'):
        compiled = writer_prompts.system_for(kind, context)
        assert register.splitlines()[0] not in compiled
        labels = {b['label'] for b in writer_prompts.segments(kind, context)}
        assert 'PRESENTATION' not in labels

_HERO_GRAMMAR_MARKER = 'A synthetic hero-grammar sentence unique to this test.'

def _clone_pack_with_a_new_law_label(themes_root, pack_id: str):
    import json
    import shutil
    root = Path(__file__).resolve().parents[2]
    dest = themes_root / pack_id
    shutil.copytree(root / 'packages' / 'rpg', dest)
    genre = json.loads((dest / 'genre.json').read_text(encoding='utf-8'))
    genre['id'] = pack_id
    genre['laws']['hero_grammar'] = _HERO_GRAMMAR_MARKER
    genre['prompts']['card_prompt'] = f"{_HERO_GRAMMAR_MARKER}\n\n{genre['prompts']['card_prompt']}"
    (dest / 'genre.json').write_text(json.dumps(genre), encoding='utf-8')
    return dest

def test_a_new_pack_law_label_is_claimed_once_a_pack_declares_and_authors_it(tmp_path):
    import engine
    themes_root = tmp_path / 'themes'
    themes_root.mkdir()
    _clone_pack_with_a_new_law_label(themes_root, 'zzlawlabel')
    engine.configure(data_dir=tmp_path / 'data', packages_dir=Path(__file__).resolve().parents[2] / 'packages',
                      additional_packages_dirs=(themes_root,))
    from engine.core import genres
    genres.load()
    assert not genres.quarantined(), genres.quarantined()
    from engine.core.services import writer_prompts
    context = {'genre': 'zzlawlabel'}

    compiled = writer_prompts.system_for('card_prompt', context)
    assert _HERO_GRAMMAR_MARKER in compiled
    blocks = writer_prompts.segments('card_prompt', context)
    assert sum(b['chars'] for b in blocks) == len(compiled)
    assert 'HERO GRAMMAR' in {b['label'] for b in blocks}

    rpg_compiled = writer_prompts.system_for('card_prompt', {'genre': 'rpg'})
    assert _HERO_GRAMMAR_MARKER not in rpg_compiled
    rpg_labels = {b['label'] for b in writer_prompts.segments('card_prompt', {'genre': 'rpg'})}
    assert 'HERO GRAMMAR' not in rpg_labels
