""""""
import sqlite3

import pytest

from engine.core import db


def test_a_missing_library_is_named_and_never_created(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    monkeypatch.setattr(db, "db_path", lambda: path)
    with pytest.raises(sqlite3.OperationalError, match="not created yet"):
        db.connect_read()
    assert not path.exists()


def test_a_read_connection_stays_read_only_when_it_falls_back(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    made = sqlite3.connect(path)
    made.execute("PRAGMA journal_mode=WAL")
    made.execute("CREATE TABLE t (x)")
    made.commit()
    made.close()
    monkeypatch.setattr(db, "db_path", lambda: path)
    real = sqlite3.connect

    def refuse_read_only(target, *args, **kwargs):
        if kwargs.get("uri"):
            raise sqlite3.OperationalError("unable to open database file")
        return real(target, *args, **kwargs)

    monkeypatch.setattr(db.sqlite3, "connect", refuse_read_only)
    conn = db.connect_read()
    assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 0
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("INSERT INTO t VALUES (1)")
    conn.close()


def test_a_traceback_in_the_report_keeps_our_frames_and_the_error():
    from server.report import _short_tracebacks
    lines = [
        "INFO: started",
        "Traceback (most recent call last):",
        '  File "C:\\\\Users\\\\x\\\\AppData\\\\Local\\\\castden\\\\venvs\\\\v\\\\Lib\\\\site-packages\\\\fastapi\\\\concurrency.py", line 29, in cm',
        "    yield await run_in_threadpool(cm.__enter__)",
        "          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^",
        '  File "C:\\\\Python\\\\pythoncore-3.14-64\\\\Lib\\\\contextlib.py", line 141, in __enter__',
        "    return next(self.gen)",
        '  File "D:\\\\castmaker\\\\engine\\\\core\\\\deps.py", line 20, in get_read_db',
        "    conn = connect_read()",
        "sqlite3.OperationalError: unable to open database file",
        "after",
    ]
    assert _short_tracebacks(lines) == [
        "INFO: started",
        "Traceback (library frames left out):",
        '  File "D:\\\\castmaker\\\\engine\\\\core\\\\deps.py", line 20, in get_read_db',
        "    conn = connect_read()",
        "sqlite3.OperationalError: unable to open database file",
        "after",
    ]
