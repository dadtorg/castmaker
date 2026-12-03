""""""
import asyncio
import json
from pathlib import Path

import pytest

@pytest.fixture
def catalogue(tmp_path):
    import engine
    from server.studio_schema import install

    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages',
                     comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError('No provider calls in tests')))
    from engine.core import db, genres
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.jobs import JobPools

    genres.load()
    install(tmp_path / 'catalog.db')
    conn = db.connect()
    db.verify_schema(conn)

    class InertWriter:
        name = 'synthetic'

        async def write(self, kind, context):
            raise AssertionError('This queue test must not invoke a writer')

    pools = JobPools(InertWriter(), ComfyRenderer())
    yield conn, pools, tmp_path
    conn.close()

def card_with_prompt(conn):
    from engine.core.routes.cards import create_card
    from engine.core.schemas import CardCreate

    card = create_card(CardCreate(category='rpg', name='Synthetic Knight', age=31), conn)
    conn.execute('UPDATE cards SET prompt=? WHERE id=?', ('A knight carries a shield.', card['id']))
    conn.commit()
    return card

def queue_portrait(conn, pools, card):
    return pools.enqueue(conn, 'render', 'portrait_render', 'Portrait', 'card', card['id'],
                         {'seed': 42}, card_id=card['id'])

def test_render_enqueue_freezes_package_writer_graph_and_portrait_canvas(catalogue):
    conn, pools, _ = catalogue
    card = card_with_prompt(conn)
    job = queue_portrait(conn, pools, card)
    payload = json.loads(job['payload'])
    spec = payload['render_spec']
    assert (spec['width'], spec['height']) == (1184, 2112)
    assert spec['stored_prompt'] == 'A knight carries a shield.'
    assert spec['workflow_sha256']
    assert payload['package_ref']['digest']
    assert payload['writer_configuration_ref']['digest']
    assert conn.execute('SELECT COUNT(*) FROM package_versions').fetchone()[0] == 1
    assert conn.execute('SELECT COUNT(*) FROM writer_configurations').fetchone()[0] == 1
    again = queue_portrait(conn, pools, card)
    assert again['id'] == job['id'] and again['deduped']

def test_tampered_frozen_graph_is_refused_before_provider_work(catalogue):
    conn, pools, _ = catalogue
    job = queue_portrait(conn, pools, card_with_prompt(conn))
    from engine.core.services.render_specs import validate_request
    spec = json.loads(job['payload'])['render_spec']
    spec['seed'] += 1
    with pytest.raises(ValueError, match='digest mismatch'):
        validate_request(spec)

def test_execution_rechecks_age_even_when_enqueue_snapshot_was_valid(catalogue):
    conn, pools, _ = catalogue
    card = card_with_prompt(conn)
    queue_portrait(conn, pools, card)
    from engine.core.services.jobs import JobRefused, claim_next
    claimed = claim_next(conn, 'render')
    conn.execute('UPDATE cards SET age=NULL WHERE id=?', (card['id'],))
    conn.commit()
    with pytest.raises(JobRefused, match='verified age'):
        asyncio.run(pools._execute(conn, claimed))
    assert conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0] == 0

def test_restart_recovery_is_bounded_and_explicit_retry_preserves_inputs(catalogue):
    conn, pools, _ = catalogue
    job = queue_portrait(conn, pools, card_with_prompt(conn))
    from engine.core.services.jobs import MAX_RESTART_RECOVERIES, claim_next, recover_interrupted
    original = json.loads(job['payload'])['render_spec']
    for number in range(MAX_RESTART_RECOVERIES):
        assert claim_next(conn, 'render')['id'] == job['id']
        assert recover_interrupted(conn, lanes=['render']) == 1
    assert claim_next(conn, 'render')['id'] == job['id']
    assert recover_interrupted(conn, lanes=['render']) == 0
    assert conn.execute('SELECT state FROM jobs WHERE id=?', (job['id'],)).fetchone()[0] == 'error'
    retried = pools.retry(conn, job['id'])
    assert retried['state'] == 'queued'
    assert json.loads(retried['payload'])['render_spec'] == original

def test_scene_stop_removes_only_current_scene_jobs(catalogue):
    conn, pools, _ = catalogue
    from engine.core.routes.scenes import create_scene
    from engine.core.schemas import SceneCreate
    first = create_scene(SceneCreate(category='rpg', title='First'), conn)
    second = create_scene(SceneCreate(category='rpg', title='Second'), conn)
    queued = []
    for scene in (first, second):
        queued.append(pools.enqueue(conn, 'writer', 'scene_direction', scene['title'], 'scene', scene['id']))
    assert pools.cancel_scene_queue(conn, first['id']) == {'writer': 1}
    assert conn.execute('SELECT id FROM jobs').fetchone()[0] == queued[1]['id']

def test_cancelled_job_cannot_publish_a_late_render(catalogue):
    conn, pools, folder = catalogue
    card = card_with_prompt(conn)
    job = queue_portrait(conn, pools, card)
    from engine.core.providers.base import RenderResult
    from engine.core.services.jobs import claim_next
    claimed = claim_next(conn, 'render')

    class CompletingRenderer:
        name = 'comfy'

        async def render(self, prompt, negative, recipe, seed):
            conn.execute('DELETE FROM jobs WHERE id=?', (job['id'],))
            conn.commit()
            return RenderResult(b'synthetic-artifact', 1184, 2112, 'synthetic', seed)

    pools.renderer = CompletingRenderer()
    asyncio.run(pools._execute(conn, claimed))
    assert conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0] == 0
    assert not [p for p in (folder / 'renders').rglob('*') if p.is_file()]  

def test_successful_render_publishes_frozen_inputs_and_durable_artifact(catalogue):
    conn, pools, folder = catalogue
    card = card_with_prompt(conn)
    job = queue_portrait(conn, pools, card)
    from engine.core.providers.base import RenderResult
    from engine.core.services.jobs import claim_next
    claimed = claim_next(conn, 'render')
    conn.execute('UPDATE cards SET prompt=? WHERE id=?', ('Changed after enqueue.', card['id']))
    conn.commit()
    calls = []

    class CompletingRenderer:
        name = 'comfy'

        async def render(self, prompt, negative, recipe, seed):
            calls.append((prompt, recipe['_render_spec']['workflow_sha256'], seed))
            return RenderResult(b'synthetic-artifact', 1184, 2112, 'synthetic', seed)

    pools.renderer = CompletingRenderer()
    asyncio.run(pools._execute(conn, claimed))
    conn.commit()
    row = conn.execute('SELECT * FROM renders').fetchone()
    assert row['prompt_snapshot'] == 'A knight carries a shield.'
    assert calls[0][0] == 'A knight carries a shield.' and calls[0][2] == 42
    assert (folder / row['file_path']).read_bytes() == b'synthetic-artifact'
    assert conn.execute('SELECT state FROM jobs WHERE id=?', (job['id'],)).fetchone()[0] == 'done'

def test_titles_taken_lists_other_live_sets_deduplicated_and_excludes_untitled(catalogue):
    conn, pools, _ = catalogue
    from engine.core.routes.scenes import create_scene
    from engine.core.schemas import SceneCreate
    from engine.core.services.jobs import _titles_taken

    this_scene = create_scene(SceneCreate(category='rpg', title='This One'), conn)
    create_scene(SceneCreate(category='rpg', title='The Storm Wall'), conn)
    dup = create_scene(SceneCreate(category='rpg', title='the storm wall'), conn)
    create_scene(SceneCreate(category='rpg'), conn)  
    archived = create_scene(SceneCreate(category='rpg', title='Left Behind'), conn)
    conn.execute("UPDATE scenes SET archived = 1 WHERE id = ?", (archived['id'],))
    conn.commit()

    taken = _titles_taken(conn, this_scene)
    assert 'This One' not in taken
    assert 'Left Behind' not in taken
    assert 'Untitled Set' not in taken
    assert sum((1 for t in taken if t.casefold() == 'the storm wall')) == 1
    assert dup['id'] != this_scene['id']

def test_titles_taken_is_capped_at_its_declared_maximum(catalogue):
    conn, pools, _ = catalogue
    from engine.core.routes.scenes import create_scene
    from engine.core.schemas import SceneCreate
    from engine.core.services.jobs import TITLES_TAKEN_MAX, _titles_taken

    this_scene = create_scene(SceneCreate(category='rpg', title='This One'), conn)
    for i in range(TITLES_TAKEN_MAX + 10):
        create_scene(SceneCreate(category='rpg', title=f'Set {i}'), conn)
    assert len(_titles_taken(conn, this_scene)) == TITLES_TAKEN_MAX

def test_entity_attributes_carried_forward_when_the_stored_values_still_validate(catalogue, monkeypatch):
    conn, pools, _ = catalogue
    from engine.core import genres
    from engine.core.services import entity_attributes

    card = card_with_prompt(conn)
    row = dict(conn.execute('SELECT * FROM cards WHERE id = ?', (card['id'],)).fetchone())
    active = genres.package_identity('rpg')
    status = entity_attributes.status(row, 'rpg', 'card')
    assert status['state'] == 'current' and status['compatible']
    assert not entity_attributes.carried_forward(row, 'rpg', 'card')

    monkeypatch.setattr(entity_attributes.genres, 'package_identity',
                        lambda gid: {**active, 'digest': 'a-different-digest'})
    status = entity_attributes.status(row, 'rpg', 'card')
    assert status['state'] == 'changed' and status['compatible']
    assert entity_attributes.carried_forward(row, 'rpg', 'card')
    assert entity_attributes.planning_snapshot(row, 'rpg', 'card') is None
    entity_attributes.require_current(row, 'card', 'rpg')  

def test_entity_attributes_still_blocks_when_stored_values_no_longer_fit(catalogue, monkeypatch):
    from engine.core import genres
    from engine.core.services import entity_attributes
    from fastapi import HTTPException

    conn, pools, _ = catalogue
    card = card_with_prompt(conn)
    row = dict(conn.execute('SELECT * FROM cards WHERE id = ?', (card['id'],)).fetchone())
    active = genres.package_identity('rpg')

    monkeypatch.setattr(entity_attributes.genres, 'package_identity',
                        lambda gid: {**active, 'digest': 'a-different-digest'})

    def _always_invalid(*args, **kwargs):
        raise genres.GenreError('synthetic: attributes no longer fit')
    monkeypatch.setattr(entity_attributes.genres, 'validate_attributes', _always_invalid)

    status = entity_attributes.status(row, 'rpg', 'card')
    assert status['state'] == 'changed' and not status['compatible']
    assert not entity_attributes.carried_forward(row, 'rpg', 'card')
    with pytest.raises(HTTPException):
        entity_attributes.require_current(row, 'card', 'rpg')

def test_runtime_paths_follow_explicit_reconfiguration(catalogue, tmp_path):
    import engine
    from engine.core.db import db_path, render_dir
    from engine.core.services.revise_notes import notes_path
    from engine.core.providers.writer_ledger import ledger_path

    location = tmp_path / 'other'
    engine.configure(data_dir=location, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    assert db_path() == location / 'catalog.db'
    assert render_dir() == location / 'renders'
    assert notes_path() == location / 'revise_notes.jsonl'
    assert ledger_path() == location / 'writer_calls.jsonl'
    assert not location.exists()

def _writer_pools(tmp_path, url):
    import engine
    from engine.core.services import jobs as jobs_module
    used, built = [], []

    class Writer:
        def __init__(self, name):
            self.name = name

        async def write(self, kind, context):
            used.append((self.name, kind))
            return {}

    def named(provider, model, *, lab, timeout):
        built.append((provider, model, lab, timeout))
        return Writer(model)

    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages',
                     writer_url=url, writer_model='synthetic/own-model', writer_key='synthetic-key', writer_factory=named)
    return jobs_module, jobs_module.JobPools(Writer('production'), object()), used, built

def test_card_chain_jobs_write_on_the_card_writer_and_sets_stay_on_the_production_writer(tmp_path):
    from engine.core.services import lab_writers
    jobs_module, pools, used, built = _writer_pools(tmp_path, 'https://openrouter.ai/api/v1')
    card = lab_writers.card_default()
    assert card == 'local:openai/gpt-6-luna'

    async def run(kind, payload):
        writer = pools._writer_for_payload(kind, payload)
        token = jobs_module._JOB_WRITER.set(writer) if writer is not None else None
        try:
            await pools._write('card_fields', {})
        finally:
            if token is not None:
                jobs_module._JOB_WRITER.reset(token)
    for kind in sorted(lab_writers.CARD_CHAIN_KINDS):
        asyncio.run(run(kind, {lab_writers.PAYLOAD_KEY: card}))
    asyncio.run(run('scene_plan', {}))
    assert used == [('openai/gpt-6-luna', 'card_fields')] * 5 + [('production', 'card_fields')]
    assert built == [('local', 'openai/gpt-6-luna', False, 240.0)]
    assert lab_writers.CARD_CHAIN_KINDS == {'card_write', 'card_prompt', 'card_looks', 'outfit_write', 'outfit_prompt'}

def test_no_card_writer_on_a_writer_address_of_your_own(tmp_path):
    from engine.core.services import lab_writers
    jobs_module, pools, used, built = _writer_pools(tmp_path, 'http://127.0.0.1:1234/v1')
    assert lab_writers.card_default() == ''
    assert pools._writer_for_payload('card_write', {}) is None
    with pytest.raises(jobs_module.JobRefused, match='not one of the configured writers'):
        pools._writer_for_payload('card_write', {lab_writers.PAYLOAD_KEY: 'local:openai/gpt-6-luna'})
    assert built == []

def test_a_claim_runs_the_row_its_own_swap_took_and_never_a_stale_read(tmp_path, monkeypatch):
    import json
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import db, genres
    genres.load()
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    from engine.core.services import jobs
    conn = db.connect()
    stamp = db.now_iso()
    conn.execute("INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, payload, priority, created_at) VALUES ('job_race', 'writer', 'card_write', 'queued', 'race', 'card', 'card_x', ?, 500, ?)", (json.dumps({'base_rev': 1}), stamp))
    conn.commit()
    real_one = jobs.one

    def stale_then_requeued(c, sql, params=()):
        row = real_one(c, sql, params)
        if row and row.get('id') == 'job_race':
            c.execute("UPDATE jobs SET payload = ? WHERE id = 'job_race'", (json.dumps({'base_rev': 2}),))
        return row
    monkeypatch.setattr(jobs, 'one', stale_then_requeued)
    claimed = jobs.claim_next(conn, 'writer')
    assert claimed is not None and json.loads(claimed['payload']) == {'base_rev': 2}
    assert claimed['state'] == 'running'
    conn.close()


def test_writing_carries_on_at_once_while_every_render_is_busy(catalogue, monkeypatch):
    import threading
    import time

    from engine.core.services.jobs import LANE_LIMITS

    conn, pools, _ = catalogue
    release = threading.Event()
    together = threading.Barrier(4, timeout=30)
    wrote = []

    async def execute(_conn, job):
        if job['lane'] == 'render':
            await asyncio.to_thread(release.wait, 30)
        else:
            await asyncio.to_thread(together.wait)
            wrote.append(job['id'])

    monkeypatch.setattr(pools, '_execute', execute)
    for index in range(LANE_LIMITS['render'] + 1):
        conn.execute("INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, payload, created_at) "
                     "VALUES (?, 'render', 'image_render', 'queued', 'r', 'image', ?, '{}', '2026-11-01T10:00:00')", (f'r{index}', f'i{index}'))
    for index in range(4):
        conn.execute("INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, payload, created_at) "
                     "VALUES (?, 'writer', 'image_write', 'queued', 'w', 'image', ?, '{}', '2026-11-01T10:00:01')", (f'w{index}', f'j{index}'))
    conn.commit()

    async def main():
        await pools.start()
        try:
            end = time.monotonic() + 30
            busy = 0
            while (len(wrote) < 4 or busy < LANE_LIMITS['render']) and time.monotonic() < end:
                await asyncio.sleep(0.05)
                busy = conn.execute("SELECT COUNT(*) FROM jobs WHERE lane = 'render' AND state = 'running'").fetchone()[0]
            assert len(wrote) == 4, 'four writing jobs had to run at the same moment, with no render released'
            assert busy == LANE_LIMITS['render']
        finally:
            release.set()
            await pools.stop()

    asyncio.run(main())

