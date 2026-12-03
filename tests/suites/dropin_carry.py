""""""
from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

@pytest.fixture
def catalog(tmp_path):
    import engine
    from server.studio_schema import install

    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages',
                     comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError('No external providers')))
    from engine.core import db, genres
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.jobs import JobPools
    from engine.core.services import export_tasks
    genres.load()
    install(tmp_path / 'catalog.db')

    class Writer:
        name = 'synthetic'
        async def write(self, *_):
            raise AssertionError('No external providers')

    pools = JobPools(Writer(), ComfyRenderer())
    app = FastAPI()
    app.state.pools = pools
    for name in ('cards', 'scenes', 'images', 'jobs', 'meta', 'labels', 'wardrobe', 'dropins', 'keywords'):
        app.include_router(importlib.import_module(f'engine.core.routes.{name}').router, prefix='/api')
    conn = db.connect()
    with TestClient(app) as client:
        yield client, conn, pools, tmp_path
    asyncio.run(export_tasks.shutdown())
    conn.close()

def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()

def character(client, name='Synthetic Knight'):
    return ok(client.post('/api/cards', json={'category': 'rpg', 'name': name, 'age': 32}), 201)

class TestGroomTravels:
    def test_groom_is_a_field_this_build_keeps_not_drops(self):
        from engine.core.services import dropin
        assert 'groom' in dropin.MODEL_KEYS
        assert 'groom' in dropin.MODEL_TEXT

    def test_groom_round_trips_through_the_envelope(self):
        from engine.core.services import dropin
        doc = {'kind': 'dropin', 'format': 1, 'model': {'name': 'Test', 'age': 32, 'groom': 'a close-cropped beard', 'subject_form': 'person'}}
        loaded = dropin.read(dropin.write(doc))
        assert loaded.doc['model']['groom'] == 'a close-cropped beard'
        assert not any(r.where.startswith('model.groom') for r in loaded.repairs)

    def test_groom_reaches_the_card_column_on_import(self, catalog):
        client, conn, pools, _ = catalog
        source = character(client, name='Bearded Knight')
        conn.execute("UPDATE cards SET groom = ?, prompt = ? WHERE id = ?", ('a braided beard', 'A photograph. Bearded Knight, a braided beard.', source['id']))
        conn.commit()
        exported = ok(client.post('/api/dropins/export', json={'card_id': source['id']}))
        applied = ok(client.post('/api/dropins/apply', json={'text': exported['line'], 'category': 'rpg'}), 201)
        row = conn.execute('SELECT groom FROM cards WHERE id = ?', (applied['created']['card_id'],)).fetchone()
        assert row['groom'] == 'a braided beard', "the card's groom column must not read empty just because the composed prompt arrived"

class TestSceneFieldsTravel:
    def test_actions_and_written_setup_are_fields_this_build_keeps(self):
        from engine.core.services import dropin
        assert {'actions', 'written_setup'} <= dropin.SCENE_KEYS

    def test_actions_survives_the_envelope_by_shape(self):
        """"""
        from engine.core.services import dropin
        doc = {'kind': 'dropin', 'format': 1, 'scene': {'title': 'A Set', 'brief': 'a brief', 'actions': ['thumb', 'not-a-real-action']}}
        loaded = dropin.read(json.dumps(doc))
        assert loaded.doc['scene']['actions'] == ['thumb', 'not-a-real-action']

    def test_an_unknown_action_is_dropped_at_the_gate_not_stored(self):
        from engine.core.services import dropin_map
        out = []
        stored = dropin_map._gate_actions(['thumb', 'not-a-real-action'], out)
        assert json.loads(stored) == ['thumb']
        assert any(r.was == 'not-a-real-action' and r.now is None for r in out)

    def test_written_setup_travels_only_for_fields_the_document_also_carries(self):
        from engine.core.services import dropin
        doc = {'kind': 'dropin', 'format': 1, 'scene': {'title': 'A Set', 'brief': 'x', 'progression': 'an arc', 'written_setup': {'progression': 'an arc', 'direction': 'a mood we never sent'}}}
        loaded = dropin.read(json.dumps(doc))
        assert loaded.doc['scene']['written_setup'] == {'progression': 'an arc'}
        assert any('written_setup' in r.where for r in loaded.repairs)

    def test_actions_and_written_setup_reach_the_scene_row_on_import(self, catalog):
        client, conn, pools, _ = catalog
        source = ok(client.post('/api/scenes', json={'category': 'rpg', 'title': 'Bridge Watch', 'brief': 'a bridge at dusk', 'progression': 'she holds the line'}), 201)
        conn.execute("UPDATE scenes SET actions = '[\"thumb\"]', written_setup = ? WHERE id = ?", (json.dumps({'progression': 'she holds the line'}), source['id']))
        conn.commit()
        exported = ok(client.post('/api/dropins/export', json={'scene_id': source['id']}))
        assert exported['doc']['scene']['actions'] == ['thumb']
        assert exported['doc']['scene']['written_setup'] == {'progression': 'she holds the line'}
        applied = ok(client.post('/api/dropins/apply', json={'text': exported['line'], 'category': 'rpg'}), 201)
        row = conn.execute('SELECT actions, written_setup FROM scenes WHERE id = ?', (applied['created']['scene_id'],)).fetchone()
        assert json.loads(row['actions']) == ['thumb']
        assert json.loads(row['written_setup']) == {'progression': 'she holds the line'}

class TestLabelsService:
    def test_find_is_case_insensitive_and_trimmed(self, catalog):
        from engine.core.services import labels as label_book
        client, conn, pools, _ = catalog
        made = ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'Intro Beat'}), 201)
        assert label_book.find(conn, 'rpg', '  intro   beat  ') == made['id']

    def test_find_returns_none_when_nothing_matches(self, catalog):
        from engine.core.services import labels as label_book
        _, conn, _, _ = catalog
        assert label_book.find(conn, 'rpg', 'Nothing Here') is None

    def test_append_places_a_label_at_the_end_of_rank_and_does_not_commit(self, catalog):
        from engine.core.services import labels as label_book
        client, conn, pools, _ = catalog
        ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'First'}), 201)
        new_id = label_book.append(conn, 'rpg', 'Second')
        conn.rollback()
        assert conn.execute('SELECT id FROM labels WHERE id = ?', (new_id,)).fetchone() is None, 'append must not commit — the caller owns the transaction'
        new_id = label_book.append(conn, 'rpg', 'Second')
        conn.commit()
        row = conn.execute('SELECT rank FROM labels WHERE id = ?', (new_id,)).fetchone()
        first = conn.execute("SELECT rank FROM labels WHERE name = 'First'").fetchone()
        assert row['rank'] > first['rank']

    def test_create_label_route_now_goes_through_the_service(self, catalog):
        client, conn, pools, _ = catalog
        first = ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'A'}), 201)
        second = ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'B'}), 201)
        ranks = {row['id']: row['rank'] for row in conn.execute('SELECT id, rank FROM labels').fetchall()}
        assert ranks[first['id']] < ranks[second['id']]

