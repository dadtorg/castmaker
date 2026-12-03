""""""
import sqlite3
from pathlib import Path

SECRETS = {
    'runpod': 'rpa_' + 'A1b2C3d4E5f6G7h8I9j0K1l2',
    'openrouter': 'sk-or-v1-' + 'abcdef0123456789abcdef0123456789',
    'civitai': '0123456789abcdef' * 2,
    'account': 'user_' + '3IBdxxQM6Sm83ntkovW0',
    'email': 'someone' + '@example.org',
}

def test_redaction_removes_keys_accounts_people_and_places(monkeypatch):
    from server import doctor
    monkeypatch.setattr(doctor, '_hosts', lambda: {'Ada-MacBook'})
    home = str(Path.home())
    text = '\n'.join([
        f"RUNPOD {SECRETS['runpod']} OPENROUTER {SECRETS['openrouter']} CIVITAI {SECRETS['civitai']}",
        f"Authorization: Bearer {SECRETS['openrouter']}",
        f"account {SECRETS['account']} mail {SECRETS['email']}",
        f"folder {home}/Library/castden and C:\\Users\\ada\\castden on Ada-MacBook",
        'renderer 203.0.113.9 and local 127.0.0.1',
    ])
    out = doctor.redact(text)
    for value in (*SECRETS.values(), home, 'C:\\Users\\ada', 'Ada-MacBook', '203.0.113.9'):
        assert value not in out, value
    assert '127.0.0.1' in out and '<this computer>' in out and '~' in out

def test_the_newest_failed_jobs_come_from_the_library(tmp_path):
    from server import doctor
    from server.studio_schema import install
    data = tmp_path / 'data'
    install(data / 'studio' / 'catalog.db')
    with sqlite3.connect(data / 'studio' / 'catalog.db') as db:
        for n, at in enumerate(('2026-01-01T00:00:00', '2026-01-02T00:00:00')):
            db.execute("INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, payload, error, priority, created_at, finished_at) "
                       "VALUES (?, 'render', 'image_render', 'error', 'IMG 01', 'image', 'img_x', '{}', ?, 500, ?, ?)",
                       (f'job_{n}', f'failure {n}', at, at))
        db.execute("INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, payload, priority, created_at) "
                   "VALUES ('job_ok', 'writer', 'card_write', 'done', 'card', 'card', 'card_x', '{}', 500, '2026-01-03T00:00:00')")
    errors = doctor.failed_jobs(data)
    assert [e['error'] for e in errors] == ['failure 1', 'failure 0']
    assert doctor.failed_jobs(tmp_path / 'nowhere') == []

def test_what_looks_wrong_names_the_missing_pieces(tmp_path):
    from server import doctor
    found = doctor.findings({}, tmp_path, [], [{'status': 'needs_attention', 'stage': 'models', 'message': 'Download stalled.'}], [])
    text = ' '.join(found)
    assert 'RUNPOD_API_KEY' in text and 'CIVITAI_TOKEN' in text and 'WRITER_API_KEY' in text
    assert 'library has not been created' in text and 'needs_attention' in text
    local = doctor.findings({'COMFY_URL': 'http://127.0.0.1:8188', 'WRITER_API_KEY': 'x'}, tmp_path, [], [], [])
    assert not any('RUNPOD' in one for one in local)
    node = doctor.node_findings({'node': '18.19.0', 'setup': 'never ran', 'env_file': False, 'disk_free_gb': 2})
    assert len(node) == 4 and 'Node.js 18.19.0' in node[0]
    assert doctor.stage_findings([{'label': 'The renderer', 'state': 'current', 'headline': 'No key.'},
                                  {'label': 'This machine', 'state': 'done', 'headline': 'All good.'}]) == ["Setup stage 'The renderer' is current: No key."]

def test_the_report_carries_no_secret_even_when_a_section_quotes_one(tmp_path, monkeypatch):
    from server import doctor, report
    from installer import environment
    settings = {'FARM_DATA': str(tmp_path), 'RUNPOD_API_KEY': SECRETS['runpod'], 'WRITER_API_KEY': SECRETS['openrouter']}
    monkeypatch.setattr(environment, 'load', lambda **_: dict(settings))
    monkeypatch.setattr(report, 'build', lambda *a, **k: f"settings {SECRETS['runpod']} {SECRETS['account']} {Path.home()}")
    import server.ladder as ladder
    monkeypatch.setattr(ladder, 'build', lambda *a, **k: {'stages': [{'id': 'renderer', 'label': 'The renderer', 'state': 'current', 'headline': f"key {SECRETS['openrouter']}"}]})
    text = doctor.markdown(doctor.build({'node': '22.1.0', 'setup': 'ready', 'env_file': True}))
    for value in (SECRETS['runpod'], SECRETS['openrouter'], SECRETS['account'], str(Path.home())):
        assert value not in text
    assert '| RUNPOD_API_KEY | set |' in text and '| CIVITAI_TOKEN | not set |' in text
    assert "Setup stage 'The renderer' is current" in text
    assert text.startswith('### Castmaker diagnostic report')


def test_the_top_of_the_report_names_server_errors():
    from server import doctor

    found = doctor.output_findings(["[castmaker] 409 POST /api/x: No rented machine is running.", "INFO: other",
                                    "[castmaker] 500 POST /api/y: unexpected KeyError, traceback below"])
    assert any("1 internal error" in line and "KeyError" in line for line in found)
    assert any("1 recent request" in line and "No rented machine" in line for line in found)
    assert doctor.output_findings(["INFO: fine"]) == []


def test_each_refused_or_failed_request_reaches_the_server_output(capsys):
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from server.app import create_app

    app = create_app()

    @app.get("/api/fixture/refused")
    def refused():
        raise HTTPException(409, {"code": "conflict", "message": "No rented machine is running."})

    @app.get("/api/fixture/broken")
    def broken():
        raise KeyError("fixture")

    with TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1:8421") as client:
        assert client.get("/api/fixture/refused").status_code == 409
        assert client.get("/api/fixture/broken").status_code == 500
    printed = capsys.readouterr().err
    assert "[castmaker] 409 GET /api/fixture/refused: No rented machine is running." in printed
    assert "[castmaker] 500 GET /api/fixture/broken: unexpected KeyError" in printed

