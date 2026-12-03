""""""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

PRIORITY_URGENT = 0        
PRIORITY_INTERACTIVE = 10  
PRIORITY_NORMAL = 100      
PRIORITY_BATCH = 500       
PRIORITY_BACKFILL = 900    

PRIORITY_NAMES: dict[int, str] = {
    PRIORITY_URGENT: "urgent",
    PRIORITY_INTERACTIVE: "interactive",
    PRIORITY_NORMAL: "normal",
    PRIORITY_BATCH: "batch",
    PRIORITY_BACKFILL: "backfill",
}

STATES = ("queued", "leased", "done", "dead", "cancelled")

DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_LEASE_SECONDS = 300

GUIDANCE_WITHOUT_NEGATIVE = 1.0

_ALWAYS = "1 = 1"
_NEVER = "1 = 0"

SCHEMA_VERSION = 1

_MIGRATION_1: tuple[str, ...] = (
    """
    CREATE TABLE tickets (
      id                TEXT PRIMARY KEY,
      request_digest    TEXT NOT NULL UNIQUE,

      -- what to render. The whole of it.
      prompt            TEXT NOT NULL,
      negative          TEXT NOT NULL DEFAULT '',
      recipe            TEXT NOT NULL,
      -- the resolved recipe's CONTENTS, not its id: a local pack may override
      -- a shipped recipe by reusing the id, so hashing the id alone makes two
      -- machines compute one digest for different work.
      recipe_digest     TEXT NOT NULL,
      -- a concurrency bucket, NOT a recipe's `engine` (a sampler chain). One
      -- word for both either stops the farm or makes a single-threaded
      -- renderer advertise one free slot per sampler chain.
      engine_pool       TEXT NOT NULL DEFAULT '',
      seed              INTEGER NOT NULL,
      width             INTEGER NOT NULL,
      height            INTEGER NOT NULL,

      -- who asked, for traceability only. Never used for scheduling.
      source            TEXT NOT NULL DEFAULT '',

      priority          INTEGER NOT NULL DEFAULT 100,
      state             TEXT NOT NULL DEFAULT 'queued'
                        CHECK (state IN
                               ('queued','leased','done','dead','cancelled')),

      -- the lease. owner is for humans; token authorises a result.
      lease_owner       TEXT,
      lease_token       TEXT,
      lease_expires_at  TEXT,

      attempts          INTEGER NOT NULL DEFAULT 0,
      max_attempts      INTEGER NOT NULL DEFAULT 5,
      last_error        TEXT,

      -- what came out. ADR 0007 makes a frame's filename the sha256 of its own
      -- pixels, unknowable until after the render returns, so without this
      -- column there is no path from a `done` ticket to its frame anywhere in
      -- the interface -- which breaks idempotency, retention and fan-in at once.
      result            TEXT,

      -- set when an operator cancels a ticket already being rendered. The
      -- render is not interrupted; its result is dropped when it arrives.
      cancel_requested  INTEGER NOT NULL DEFAULT 0,

      created_at        TEXT NOT NULL,
      leased_at         TEXT,
      finished_at       TEXT
    )
    """,
    
    "CREATE INDEX idx_tickets_claim ON tickets (state, priority, created_at)",
    
    "CREATE INDEX idx_tickets_lease ON tickets (lease_expires_at)"
    " WHERE state = 'leased'",
    
    "CREATE INDEX idx_tickets_finished ON tickets (finished_at)"
    " WHERE finished_at IS NOT NULL",
)

MIGRATIONS: tuple[tuple[str, ...], ...] = (_MIGRATION_1,)

class QueueError(RuntimeError):
    """"""

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

def iso(moment: datetime) -> str:
    """"""
    return (moment.astimezone(timezone.utc)
            .isoformat(timespec="milliseconds").replace("+00:00", "Z"))

def _at(now: datetime | None) -> datetime:
    return now if now is not None else utcnow()

def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """"""
    if path is None:
        from . import config  
        p = config.db_path()
    else:
        p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

class Connections:
    """"""

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = path
        self._local = threading.local()

    def mine(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = connect(self._path)
            self._local.conn = conn
        return conn

    def close_mine(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

def init(conn: sqlite3.Connection) -> None:
    """"""
    have = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if have > SCHEMA_VERSION:
        raise QueueError(
            f"this queue database is at schema version {have} and this build "
            f"knows version {SCHEMA_VERSION}. It was written by a newer "
            f"Castmaker. Upgrade, or point FARM_DB at a different file."
        )
    if have == 0 and _has_tickets_table(conn):
        raise QueueError(
            "this queue database has a `tickets` table but no schema version "
            "stamp, so it predates the migration ladder and this build cannot "
            "tell which columns it has. Point FARM_DB at a new file; a queue "
            "database holds work in flight, never anything not reproducible."
        )

    for step in range(have, SCHEMA_VERSION):
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in MIGRATIONS[step]:
                conn.execute(statement)

            conn.execute(f"PRAGMA user_version = {step + 1}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

def _has_tickets_table(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tickets'"
    ).fetchone()
    return row is not None

def _row(cur: sqlite3.Cursor | sqlite3.Connection, sql: str,
         args: tuple = ()) -> dict[str, Any] | None:
    r = cur.execute(sql, args).fetchone()
    return dict(r) if r is not None else None

def _held_ticket(conn: sqlite3.Connection, ticket_id: str, owner: str,
                 token: str) -> dict[str, Any] | None:
    """"""
    return _row(
        conn,
        "SELECT attempts, max_attempts, cancel_requested FROM tickets"
        " WHERE id = ? AND state = 'leased' AND lease_owner = ?"
        " AND lease_token = ?",
        (ticket_id, owner, token),
    )

def rendered_negative(negative: str, *, guidance: float) -> str:
    """"""
    return "" if guidance <= GUIDANCE_WITHOUT_NEGATIVE else negative

def request_digest(*, prompt: str, negative: str, recipe: str,
                   recipe_digest: str, engine_pool: str, guidance: float,
                   seed: int, width: int, height: int) -> str:
    """"""
    blob = "\x1f".join([
        prompt,
        rendered_negative(negative, guidance=guidance),
        recipe,
        recipe_digest,
        engine_pool,
        str(int(seed)),
        str(int(width)),
        str(int(height)),
    ])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()

def _new_id() -> str:
    return f"tkt_{secrets.token_hex(8)}"

def enqueue(
    conn: sqlite3.Connection,
    *,
    prompt: str,
    recipe: str,
    recipe_digest: str,
    guidance: float,
    seed: int,
    width: int,
    height: int,
    negative: str = "",
    engine_pool: str = "",
    priority: int = PRIORITY_NORMAL,
    source: str = "",
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    now: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    """"""
    if not prompt.strip():
        raise QueueError("prompt is empty -- there is nothing to render")
    if not recipe.strip():
        raise QueueError("recipe is empty -- nothing says how to render it")
    if not recipe_digest.strip():
        raise QueueError(
            f"recipe_digest is empty for recipe {recipe!r}. It must be a "
            f"digest of the RESOLVED recipe's contents: a local pack may "
            f"override a shipped recipe by reusing its id, so an empty or "
            f"id-derived digest makes two machines compute one identity for "
            f"two different renders."
        )
    if width <= 0 or height <= 0:
        raise QueueError(f"size must be positive, got {width}x{height}")
    if max_attempts < 1:
        raise QueueError(f"max_attempts must be at least 1, got {max_attempts}")

    live_negative = rendered_negative(negative, guidance=guidance)
    h = request_digest(prompt=prompt, negative=negative, recipe=recipe,
                       recipe_digest=recipe_digest, engine_pool=engine_pool,
                       guidance=guidance, seed=seed, width=width, height=height)
    existing = _row(conn, "SELECT * FROM tickets WHERE request_digest = ?", (h,))
    if existing is not None:

        if existing["state"] == "cancelled":
            return _reopen_cancelled(conn, existing["id"]), True
        return existing, False

    ticket_id = _new_id()
    stamp = iso(_at(now))
    try:
        conn.execute(
            "INSERT INTO tickets (id, request_digest, prompt, negative, recipe,"
            " recipe_digest, engine_pool, seed, width, height, source, priority,"
            " state, attempts, max_attempts, cancel_requested, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'queued',0,?,0,?)",
            (ticket_id, h, prompt, live_negative, recipe, recipe_digest,
             engine_pool, int(seed), int(width), int(height), source,
             int(priority), int(max_attempts), stamp),
        )
    except sqlite3.IntegrityError:

        again = _row(conn, "SELECT * FROM tickets WHERE request_digest = ?", (h,))
        if again is None:  # pragma: no cover -- UNIQUE fired on nothing
            raise
        return again, False

    created = _row(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    assert created is not None
    return created, True

def _reopen_cancelled(conn: sqlite3.Connection, ticket_id: str) -> dict[str, Any]:
    """"""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "UPDATE tickets SET state = 'queued', attempts = 0,"
            " cancel_requested = 0, finished_at = NULL, last_error = NULL,"
            " result = NULL, lease_owner = NULL, lease_token = NULL,"
            " lease_expires_at = NULL"
            " WHERE id = ? AND state = 'cancelled'",
            (ticket_id,),
        )
        out = _row(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    assert out is not None
    return out

def _serves_filter(serves: Iterable[str] | None) -> tuple[str, list[Any]]:
    """"""
    if serves is None:
        return _ALWAYS, []
    ids = sorted({str(r) for r in serves})
    if not ids:
        return _NEVER, []   
    return f"recipe IN ({','.join('?' for _ in ids)})", list(ids)

def _pool_filter(free_pools: Iterable[str] | None) -> tuple[str, list[Any]]:
    """"""
    if free_pools is None:
        return _ALWAYS, []
    pools = sorted({str(p) for p in free_pools})
    if not pools:
        return _NEVER, []   

    marks = ",".join("?" for _ in pools)
    return f"(engine_pool = '' OR engine_pool IN ({marks}))", list(pools)

def _eligibility(serves: Iterable[str] | None,
                 free_pools: Iterable[str] | None) -> tuple[str, list[Any]]:
    """"""
    recipe_sql, recipe_args = _serves_filter(serves)
    pool_sql, pool_args = _pool_filter(free_pools)
    return f"({recipe_sql}) AND ({pool_sql})", recipe_args + pool_args

def lease(
    conn: sqlite3.Connection,
    *,
    owner: str,
    n: int = 1,
    serves: Iterable[str] | None = None,
    free_pools: Iterable[str] | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """"""
    if n < 1:
        raise QueueError(f"lease size must be at least 1, got {n}")
    if not owner.strip():
        raise QueueError(
            "lease owner must be named -- an anonymous lease cannot be traced "
            "back to the machine holding it when it stops being renewed"
        )

    moment = _at(now)
    expires = iso(moment + timedelta(seconds=lease_seconds))
    stamp = iso(moment)
    eligible, args = _eligibility(serves, free_pools)

    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            f"SELECT id FROM tickets WHERE state = 'queued' AND {eligible}"
            " ORDER BY priority ASC, created_at ASC, rowid ASC LIMIT ?",
            (*args, int(n)),
        ).fetchall()
        taken: list[dict[str, Any]] = []
        for row in rows:
            token = secrets.token_hex(16)
            cur = conn.execute(
                "UPDATE tickets SET state = 'leased', lease_owner = ?,"
                " lease_token = ?, lease_expires_at = ?, leased_at = ?,"
                " attempts = attempts + 1"
                " WHERE id = ? AND state = 'queued'",
                (owner, token, expires, stamp, row["id"]),
            )
            if cur.rowcount != 1:  # pragma: no cover -- we hold the write lock
                continue
            got = _row(conn, "SELECT * FROM tickets WHERE id = ?", (row["id"],))
            assert got is not None
            taken.append(got)
        conn.execute("COMMIT")
        return taken
    except Exception:
        conn.execute("ROLLBACK")
        raise

def renew(
    conn: sqlite3.Connection,
    ticket_id: str,
    *,
    owner: str,
    token: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    now: datetime | None = None,
) -> bool:
    """"""
    expires = iso(_at(now) + timedelta(seconds=lease_seconds))
    cur = conn.execute(
        "UPDATE tickets SET lease_expires_at = ?"
        " WHERE id = ? AND state = 'leased' AND lease_owner = ?"
        " AND lease_token = ?",
        (expires, ticket_id, owner, token),
    )
    return cur.rowcount == 1

def complete(
    conn: sqlite3.Connection,
    ticket_id: str,
    *,
    owner: str,
    token: str,
    result: str,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """"""
    if not result.strip():
        raise QueueError(
            f"complete() needs the result for ticket {ticket_id}: the frame's "
            f"content address. A ticket that reaches `done` with nothing "
            f"recorded has no path to its own frame. A render that produced "
            f"no file is a fail(), not a complete()."
        )
    stamp = iso(_at(now))
    conn.execute("BEGIN IMMEDIATE")
    try:
        current = _held_ticket(conn, ticket_id, owner, token)
        if current is None:
            conn.execute("COMMIT")
            return None
        final = "cancelled" if current["cancel_requested"] else "done"
        conn.execute(
            "UPDATE tickets SET state = ?, result = ?, finished_at = ?,"
            " lease_owner = NULL, lease_token = NULL, lease_expires_at = NULL"
            " WHERE id = ? AND state = 'leased' AND lease_owner = ?"
            " AND lease_token = ?",
            (final, result, stamp, ticket_id, owner, token),
        )
        out = _row(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        conn.execute("COMMIT")
        return out
    except Exception:
        conn.execute("ROLLBACK")
        raise

def fail(
    conn: sqlite3.Connection,
    ticket_id: str,
    *,
    owner: str,
    token: str,
    error: str,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """"""
    stamp = iso(_at(now))
    conn.execute("BEGIN IMMEDIATE")
    try:
        current = _held_ticket(conn, ticket_id, owner, token)
        if current is None:
            conn.execute("COMMIT")
            return None

        if current["cancel_requested"]:
            state, finished = "cancelled", stamp
        elif current["attempts"] >= current["max_attempts"]:
            state, finished = "dead", stamp
        else:
            state, finished = "queued", None

        conn.execute(
            "UPDATE tickets SET state = ?, last_error = ?, finished_at = ?,"
            " lease_owner = NULL, lease_token = NULL, lease_expires_at = NULL"
            " WHERE id = ? AND state = 'leased' AND lease_owner = ?"
            " AND lease_token = ?",
            (state, error[:2000], finished, ticket_id, owner, token),
        )
        out = _row(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        conn.execute("COMMIT")
        return out
    except Exception:
        conn.execute("ROLLBACK")
        raise

def release(
    conn: sqlite3.Connection,
    ticket_id: str,
    *,
    owner: str,
    token: str,
    reason: str = "",
) -> dict[str, Any] | None:
    """"""
    conn.execute("BEGIN IMMEDIATE")
    try:
        current = _held_ticket(conn, ticket_id, owner, token)
        if current is None:
            conn.execute("COMMIT")
            return None
        if current["cancel_requested"]:
            conn.execute(
                "UPDATE tickets SET state = 'cancelled', lease_owner = NULL,"
                " lease_token = NULL, lease_expires_at = NULL, last_error = ?"
                " WHERE id = ? AND state = 'leased' AND lease_owner = ?"
                " AND lease_token = ?",
                (reason[:2000] or None, ticket_id, owner, token),
            )
        else:
            conn.execute(
                "UPDATE tickets SET state = 'queued', lease_owner = NULL,"
                " lease_token = NULL, lease_expires_at = NULL,"
                " attempts = MAX(0, attempts - 1), last_error = ?"
                " WHERE id = ? AND state = 'leased' AND lease_owner = ?"
                " AND lease_token = ?",
                (reason[:2000] or None, ticket_id, owner, token),
            )
        out = _row(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
        conn.execute("COMMIT")
        return out
    except Exception:
        conn.execute("ROLLBACK")
        raise

def reap(conn: sqlite3.Connection, *,
         now: datetime | None = None) -> dict[str, int]:
    """"""
    stamp = iso(_at(now))
    conn.execute("BEGIN IMMEDIATE")
    try:
        expired = conn.execute(
            "SELECT id, attempts, max_attempts, cancel_requested FROM tickets"
            " WHERE state = 'leased' AND lease_expires_at IS NOT NULL"
            " AND lease_expires_at < ?",
            (stamp,),
        ).fetchall()
        requeued = dead = cancelled = 0
        for row in expired:
            if row["cancel_requested"]:
                state, finished = "cancelled", stamp
                cancelled += 1
            elif row["attempts"] >= row["max_attempts"]:
                state, finished = "dead", stamp
                dead += 1
            else:
                state, finished = "queued", None
                requeued += 1
            conn.execute(
                "UPDATE tickets SET state = ?, finished_at = ?,"
                " lease_owner = NULL, lease_token = NULL,"
                " lease_expires_at = NULL,"
                " last_error = COALESCE(last_error, 'lease expired')"
                " WHERE id = ? AND state = 'leased'",
                (state, finished, row["id"]),
            )
        conn.execute("COMMIT")
        return {"requeued": requeued, "dead": dead, "cancelled": cancelled}
    except Exception:
        conn.execute("ROLLBACK")
        raise

@dataclass(frozen=True)
class Stuck:
    """"""
    queued: int
    leasable: int
    blocked_by_recipe: dict[str, int]
    blocked_by_pool: dict[str, int]
    note: str

def _listing(counts: dict[str, int]) -> str:
    """"""
    return ", ".join(f"{name or 'any pool'} ({n})"
                     for name, n in sorted(counts.items()))

def _standstill_note(*, queued: int, leasable: int,
                     blocked_by_recipe: dict[str, int],
                     blocked_by_pool: dict[str, int],
                     serves_nothing: bool, pools_saturated: bool) -> str:
    """"""
    if leasable:
        return (f"{leasable} of {queued} queued ticket(s) can be leased now; "
                f"nothing is stuck.")
    if queued == 0:
        return ("The lake is empty. An empty lease is the correct answer here, "
                "not a symptom.")
    if serves_nothing:
        return (f"This worker declares no recipes, so it is eligible for "
                f"nothing. {queued} ticket(s) are queued and waiting for a "
                f"worker that declares one.")
    if pools_saturated:
        return (f"Every engine pool this worker runs is busy. {queued} "
                f"ticket(s) are queued and will move as a slot frees.")
    if blocked_by_recipe:
        blocked = sum(blocked_by_recipe.values())
        note = (f"{blocked} of {queued} queued ticket(s) name a recipe this "
                f"worker cannot serve: {_listing(blocked_by_recipe)}. Install "
                f"those models here, or start a worker that already has them. "
                f"The farm is not dead -- this worker is not equipped for what "
                f"is in it.")
        if blocked_by_pool:
            note += (f" A further {sum(blocked_by_pool.values())} wait on a "
                     f"busy pool: {_listing(blocked_by_pool)}.")
        return note

    return (f"{sum(blocked_by_pool.values())} of {queued} queued ticket(s) are "
            f"waiting for a free slot: {_listing(blocked_by_pool)}. No model "
            f"is missing; this is capacity.")

def stuck(conn: sqlite3.Connection, *,
          serves: Iterable[str] | None = None,
          free_pools: Iterable[str] | None = None) -> Stuck:
    """"""
    recipe_sql, recipe_args = _serves_filter(serves)
    pool_sql, pool_args = _pool_filter(free_pools)
    eligible, eligible_args = _eligibility(serves, free_pools)

    conn.execute("BEGIN")
    try:
        queued = int(conn.execute(
            "SELECT COUNT(*) AS n FROM tickets WHERE state = 'queued'"
        ).fetchone()["n"])
        leasable = int(conn.execute(
            f"SELECT COUNT(*) AS n FROM tickets"
            f" WHERE state = 'queued' AND {eligible}",
            tuple(eligible_args),
        ).fetchone()["n"])
        by_recipe = {
            r["recipe"]: r["n"] for r in conn.execute(
                f"SELECT recipe, COUNT(*) AS n FROM tickets"
                f" WHERE state = 'queued' AND NOT ({recipe_sql})"
                f" GROUP BY recipe",
                tuple(recipe_args),
            )
        }
        by_pool = {
            r["engine_pool"]: r["n"] for r in conn.execute(
                f"SELECT engine_pool, COUNT(*) AS n FROM tickets"
                f" WHERE state = 'queued' AND ({recipe_sql})"
                f" AND NOT ({pool_sql}) GROUP BY engine_pool",
                (*recipe_args, *pool_args),
            )
        }
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return Stuck(
        queued=queued,
        leasable=leasable,
        blocked_by_recipe=by_recipe,
        blocked_by_pool=by_pool,
        note=_standstill_note(
            queued=queued, leasable=leasable, blocked_by_recipe=by_recipe,
            blocked_by_pool=by_pool,
            serves_nothing=recipe_sql == _NEVER,
            pools_saturated=pool_sql == _NEVER,
        ),
    )

def cancel(conn: sqlite3.Connection,
           ticket_ids: Iterable[str]) -> dict[str, int]:
    """"""
    ids = list(ticket_ids)
    if not ids:
        return {"cancelled": 0, "pending": 0, "ignored": 0}
    marks = ",".join("?" for _ in ids)
    conn.execute("BEGIN IMMEDIATE")
    try:
        done_now = conn.execute(
            f"UPDATE tickets SET state = 'cancelled', cancel_requested = 1"
            f" WHERE state = 'queued' AND id IN ({marks})",
            tuple(ids),
        ).rowcount
        pending = conn.execute(
            f"UPDATE tickets SET cancel_requested = 1"
            f" WHERE state = 'leased' AND id IN ({marks})",
            tuple(ids),
        ).rowcount
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"cancelled": done_now, "pending": pending,
            "ignored": len(ids) - done_now - pending}

def reprioritise(conn: sqlite3.Connection, ticket_ids: Iterable[str],
                 priority: int) -> int:
    """"""
    ids = list(ticket_ids)
    if not ids:
        return 0
    marks = ",".join("?" for _ in ids)
    cur = conn.execute(
        f"UPDATE tickets SET priority = ?"
        f" WHERE state = 'queued' AND id IN ({marks})",
        (int(priority), *ids),
    )
    return cur.rowcount

def revive(conn: sqlite3.Connection, ticket_ids: Iterable[str]) -> int:
    """"""
    ids = list(ticket_ids)
    if not ids:
        return 0
    marks = ",".join("?" for _ in ids)
    cur = conn.execute(
        f"UPDATE tickets SET state = 'queued', attempts = 0,"
        f" finished_at = NULL, lease_owner = NULL, lease_token = NULL,"
        f" lease_expires_at = NULL"
        f" WHERE state = 'dead' AND id IN ({marks})",
        tuple(ids),
    )
    return cur.rowcount

def get(conn: sqlite3.Connection, ticket_id: str) -> dict[str, Any] | None:
    return _row(conn, "SELECT * FROM tickets WHERE id = ?", (ticket_id,))

def get_by_digest(conn: sqlite3.Connection, h: str) -> dict[str, Any] | None:
    return _row(conn, "SELECT * FROM tickets WHERE request_digest = ?", (h,))

def counts(conn: sqlite3.Connection) -> dict[str, int]:
    """"""
    out = {s: 0 for s in STATES}
    for row in conn.execute(
            "SELECT state, COUNT(*) AS n FROM tickets GROUP BY state"):
        out[row["state"]] = row["n"]
    return out

def depth_by_priority(conn: sqlite3.Connection, *,
                      now: datetime | None = None) -> list[dict[str, Any]]:
    """"""
    moment = _at(now)
    rows = conn.execute(
        "SELECT priority, COUNT(*) AS queued, MIN(created_at) AS oldest"
        " FROM tickets WHERE state = 'queued' GROUP BY priority"
        " ORDER BY priority"
    ).fetchall()
    out = []
    for r in rows:
        oldest = datetime.fromisoformat(r["oldest"])
        out.append({
            "priority": r["priority"],
            "tier": PRIORITY_NAMES.get(r["priority"], str(r["priority"])),
            "queued": r["queued"],
            "oldest_wait_s": round((moment - oldest).total_seconds(), 1),
        })
    return out

def in_flight(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """"""
    rows = conn.execute(
        "SELECT id, lease_owner, leased_at, priority, recipe, engine_pool,"
        " prompt FROM tickets WHERE state = 'leased' ORDER BY leased_at ASC"
    ).fetchall()
    return [dict(r) for r in rows]

def completed_since(conn: sqlite3.Connection, moment: datetime) -> int:
    """"""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM tickets"
        " WHERE state = 'done' AND finished_at > ?",
        (iso(moment),),
    ).fetchone()
    return int(row["n"])
