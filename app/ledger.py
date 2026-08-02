"""The ledger. SQLite in WAL mode, and the only store in this system permitted to
be the system of record.

WHY THIS EXISTS
---------------
The signed framework agreement, article 9, binds us as processor under GDPR
article 28 to implement "controle d'acces nominatif, gestion des identifiants,
cloisonnement, journalisation", to notify any breach within 72 hours, and to
help the client answer data subject requests. Those are contractual, not
aspirational, and three of them were not satisfiable by the previous design:

* **Nominative access control.** Every audit row said `claude` or `admin`. The
  record could not name a person, a connector or a session, so "who asked" was
  unanswerable and a 72 hour breach notification could not be scoped.
* **Cloisonnement.** Nothing carried a partition, so no query could answer
  "what did AI reach inside Les Mills Italy".
* **Data subject rights.** There was no erasure path at all.

And one correctness defect underneath all of it. The chain append was

    SELECT max(seq), hash  ->  compute  ->  INSERT

serialised only by a `threading.RLock`, with no transaction anywhere in the
application. A Python mutex is process local. The moment a second worker exists
two threads read the same head and the chain **forks silently**, still verifying
along one branch. An evidence chain whose integrity rests on a mutex is not
evidence.

`BEGIN IMMEDIATE` makes that serialisation a property of the database, enforced
across processes. Verified: a second concurrent writer receives
`database is locked` rather than producing a fork.

THE DIVISION OF LABOUR
----------------------
Anything **non deterministic or paid for** belongs here. Anything **deterministic
and recomputable** belongs in DuckDB.

    ledger (here)          decisions and evidence: the chain, exclusions,
                           object intents, erasures, identity
    DuckDB                 derived and rebuildable: chunks, entities, vectors,
                           the governed views, the materialised policy decision
    MinIO                  bytes, content addressed, never authoritative

Lose DuckDB entirely and it can be rebuilt from this file plus the objects.

DuckDB reads this file live with `ATTACH ... (TYPE sqlite, READ_ONLY)`, so the
governed views join it with no ETL and no sync lag. READ_ONLY is mandatory: a
read write attach takes DuckDB's own lock on the file and reintroduces exactly
the problem this module removes.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import config

GENESIS = "0" * 64

# The payload format is versioned. Rows written by the DuckDB implementation are
# imported with their ORIGINAL hashes intact and verified with the v1 formula;
# rows written here use v2, which additionally covers identity and scope. The
# first v2 row chains onto the last v1 hash, so the chain stays continuous across
# the boundary. Rewriting the old hashes to a new format would have destroyed the
# very evidence the chain exists to preserve.
CHAIN_V1 = 1
CHAIN_V2 = 2

LEDGER_PATH = os.getenv(
    "LEDGER_PATH",
    str(Path(getattr(config, "DUCKDB_PATH", "/data/duckdb/pfg.duckdb")).parent.parent
        / "ledger" / "ledger.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key         TEXT PRIMARY KEY,
    value       TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    seq           INTEGER PRIMARY KEY,
    ts            TEXT    NOT NULL,
    chain_version INTEGER NOT NULL DEFAULT 2,
    actor_kind    TEXT    NOT NULL,
    actor_id      TEXT    NOT NULL,
    actor_label   TEXT,
    session_id    TEXT,
    scope         TEXT    NOT NULL,
    action        TEXT    NOT NULL,
    doc_id        TEXT,
    detail        TEXT    NOT NULL,
    outcome       TEXT    NOT NULL,
    prev_hash     TEXT    NOT NULL,
    hash          TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_doc     ON audit_log(doc_id);
CREATE INDEX IF NOT EXISTS ix_audit_actor   ON audit_log(actor_id);
CREATE INDEX IF NOT EXISTS ix_audit_scope   ON audit_log(scope);
CREATE INDEX IF NOT EXISTS ix_audit_ts      ON audit_log(ts);
CREATE INDEX IF NOT EXISTS ix_audit_action  ON audit_log(action);

CREATE TABLE IF NOT EXISTS doc_exclusion (
    doc_id      TEXT PRIMARY KEY,
    excluded    INTEGER NOT NULL,
    reason      TEXT,
    actor_id    TEXT,
    actor_label TEXT,
    changed_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS object_op (
    op_id        TEXT PRIMARY KEY,
    intent       TEXT NOT NULL,
    bucket       TEXT,
    object_key   TEXT,
    dest_bucket  TEXT,
    doc_id       TEXT,
    sha256       TEXT,
    state        TEXT NOT NULL,
    attempts     INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    completed_at TEXT,
    error        TEXT
);
CREATE INDEX IF NOT EXISTS ix_op_state ON object_op(state);

CREATE TABLE IF NOT EXISTS erasure (
    erasure_id      TEXT PRIMARY KEY,
    doc_id          TEXT NOT NULL,
    filename        TEXT,
    sha256          TEXT,
    scope           TEXT,
    reason          TEXT,
    requested_by    TEXT,
    requested_at    TEXT NOT NULL,
    completed_at    TEXT,
    objects_removed INTEGER,
    rows_purged     INTEGER,
    certificate     TEXT
);
"""


# ------------------------------------------------------------------------ actor
@dataclass(frozen=True)
class Actor:
    """Who is acting. `scope` is the cloisonnement the contract requires."""
    kind: str = "system"          # user | assistant | pipeline | system
    id: str = "system"
    label: str = "system"
    session_id: str | None = None
    scope: str = "Group"


CURRENT_ACTOR: contextvars.ContextVar[Actor] = contextvars.ContextVar(
    "pfg_actor", default=Actor())


@contextmanager
def acting_as(actor: Actor) -> Iterator[Actor]:
    token = CURRENT_ACTOR.set(actor)
    try:
        yield actor
    finally:
        CURRENT_ACTOR.reset(token)


def _utcnow() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


# ------------------------------------------------------------------ connection
_LOCAL = threading.local()


def connect() -> sqlite3.Connection:
    """One connection per thread. SQLite objects are not safely shared."""
    con = getattr(_LOCAL, "con", None)
    if con is not None:
        return con
    Path(LEDGER_PATH).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(LEDGER_PATH, timeout=30.0, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")     # readers never block the writer
    con.execute("PRAGMA synchronous=FULL")     # an evidence store fsyncs. it is the point
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA foreign_keys=ON")
    for stmt in SCHEMA.split(";"):
        if stmt.strip():
            con.execute(stmt)
    _LOCAL.con = con
    return con


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    """A real transaction, reentrant.

    `BEGIN IMMEDIATE` takes the write lock up front rather than on first write,
    so two writers cannot both read the chain head and then discover the conflict
    at commit. That is the whole reason this module exists: the append is a read
    modify write and it has to be serialised by the database, not by a lock in
    one process's memory.

    Nesting joins the outer transaction, so a caller can wrap several ledger
    operations and get one atomic commit covering all of them.
    """
    con = connect()
    depth = getattr(_LOCAL, "depth", 0)
    if depth:
        _LOCAL.depth = depth + 1
        try:
            yield con
        finally:
            _LOCAL.depth -= 1
        return
    con.execute("BEGIN IMMEDIATE")
    _LOCAL.depth = 1
    try:
        yield con
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        _LOCAL.depth = 0


# ----------------------------------------------------------------- hash chain
def _payload(row: dict[str, Any]) -> str:
    """The bytes that are hashed. Identity and scope are inside the v2 payload on
    purpose: if they were outside it, an actor_id could be rewritten without
    breaking the chain, and a log that names the wrong person is worse than one
    that names nobody."""
    if row["chain_version"] == CHAIN_V1:
        return "|".join([str(row["seq"]), row["ts"], row["actor_id"], row["action"],
                         row["doc_id"] or "", row["detail"], row["outcome"],
                         row["prev_hash"]])
    return "|".join([str(row["seq"]), row["ts"], str(CHAIN_V2), row["actor_kind"],
                     row["actor_id"], row["session_id"] or "", row["scope"],
                     row["action"], row["doc_id"] or "", row["detail"],
                     row["outcome"], row["prev_hash"]])


def append(action: str, doc_id: str | None = None, detail: Any = None,
           outcome: str = "ok", actor: Actor | None = None) -> str:
    """Append one chained entry. Returns the new head hash.

    Call inside `tx()` to make the entry atomic with the change it records. That
    is the difference between "we log our decisions" and "a decision cannot exist
    without its record", and only the second one is evidence.
    """
    a = actor or CURRENT_ACTOR.get()
    detail_s = detail if isinstance(detail, str) else json.dumps(
        detail, ensure_ascii=False, default=str, sort_keys=True)
    with tx() as con:
        prev = con.execute(
            "SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        row = {
            "seq": (prev["seq"] + 1) if prev else 1,
            "ts": _utcnow(),
            "chain_version": CHAIN_V2,
            "actor_kind": a.kind, "actor_id": a.id, "actor_label": a.label,
            "session_id": a.session_id, "scope": a.scope,
            "action": action, "doc_id": doc_id, "detail": detail_s,
            "outcome": outcome,
            "prev_hash": prev["hash"] if prev else GENESIS,
        }
        row["hash"] = hashlib.sha256(_payload(row).encode("utf-8")).hexdigest()
        con.execute(
            """INSERT INTO audit_log (seq, ts, chain_version, actor_kind, actor_id,
                   actor_label, session_id, scope, action, doc_id, detail, outcome,
                   prev_hash, hash)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [row["seq"], row["ts"], row["chain_version"], row["actor_kind"],
             row["actor_id"], row["actor_label"], row["session_id"], row["scope"],
             row["action"], row["doc_id"], row["detail"], row["outcome"],
             row["prev_hash"], row["hash"]])
        return row["hash"]


def verify_chain() -> dict[str, Any]:
    """Recompute every hash. Verifies across the v1 and v2 boundary, because the
    imported rows keep the hashes they were written with."""
    con = connect()
    rows = con.execute("SELECT * FROM audit_log ORDER BY seq").fetchall()
    prev, v1, v2 = GENESIS, 0, 0
    for r in rows:
        d = dict(r)
        if d["prev_hash"] != prev:
            return {"intact": False, "broken_at_seq": d["seq"],
                    "reason": "prev_hash does not match the previous entry",
                    "entries": len(rows)}
        if hashlib.sha256(_payload(d).encode("utf-8")).hexdigest() != d["hash"]:
            return {"intact": False, "broken_at_seq": d["seq"],
                    "reason": "recomputed hash does not match", "entries": len(rows)}
        v1 += d["chain_version"] == CHAIN_V1
        v2 += d["chain_version"] == CHAIN_V2
        prev = d["hash"]
    return {"intact": True, "entries": len(rows), "head": prev,
            "imported_v1": v1, "native_v2": v2}


# ------------------------------------------------------------------ exclusions
def set_excluded(doc_id: str, excluded: bool, reason: str = "",
                 filename: str = "", status: str = "") -> dict[str, Any]:
    """Manual exclusion, and its evidence, in one commit.

    Previously these were two autocommits: a crash between them left a document
    withheld with no record of who withheld it, or a record of a withholding that
    never took effect.
    """
    a = CURRENT_ACTOR.get()
    with tx() as con:
        con.execute("DELETE FROM doc_exclusion WHERE doc_id = ?", [doc_id])
        if excluded:
            con.execute("INSERT INTO doc_exclusion VALUES (?,?,?,?,?,?)",
                        [doc_id, 1, (reason or "")[:500], a.id, a.label, _utcnow()])
        append("document.excluded" if excluded else "document.included",
               doc_id, {"filename": filename, "status": status,
                        "reason": reason or None},
               outcome="excluded" if excluded else "included")
    return {"doc_id": doc_id, "excluded": excluded, "reason": reason or None,
            "actor": a.label}


def exclusion(doc_id: str) -> dict[str, Any] | None:
    r = connect().execute(
        "SELECT * FROM doc_exclusion WHERE doc_id = ? AND excluded = 1",
        [doc_id]).fetchone()
    return dict(r) if r else None


def excluded_ids() -> list[str]:
    return [r["doc_id"] for r in connect().execute(
        "SELECT doc_id FROM doc_exclusion WHERE excluded = 1").fetchall()]


# --------------------------------------------------------- transactional outbox
def begin_object_op(intent: str, bucket: str, object_key: str,
                    doc_id: str | None = None, sha256: str = "",
                    dest_bucket: str = "") -> str:
    """Record the INTENT to touch object storage, before touching it.

    MinIO cannot join our transaction, and no object store can. So the intent is
    committed here first. If the process dies mid operation the ledger still says
    what should exist, and `reconcile()` finishes or compensates. Without this a
    crash between the PUT and the row insert leaves an orphan object or a
    dangling reference, and neither is detectable afterwards.

    Replay is safe because the object key is the content hash, so a repeated PUT
    of identical bytes is a no op.
    """
    op_id = uuid.uuid4().hex
    with tx() as con:
        con.execute(
            """INSERT INTO object_op (op_id, intent, bucket, object_key, dest_bucket,
                   doc_id, sha256, state, attempts, created_at)
               VALUES (?,?,?,?,?,?,?,'pending',0,?)""",
            [op_id, intent, bucket, object_key, dest_bucket or None, doc_id,
             sha256 or None, _utcnow()])
    return op_id


def complete_object_op(op_id: str) -> None:
    with tx() as con:
        con.execute(
            "UPDATE object_op SET state='done', completed_at=? WHERE op_id=?",
            [_utcnow(), op_id])


def fail_object_op(op_id: str, error: str) -> None:
    with tx() as con:
        con.execute(
            """UPDATE object_op SET state='failed', attempts=attempts+1,
                   error=?, completed_at=? WHERE op_id=?""",
            [str(error)[:500], _utcnow(), op_id])


def pending_ops(limit: int = 200) -> list[dict[str, Any]]:
    return [dict(r) for r in connect().execute(
        "SELECT * FROM object_op WHERE state='pending' ORDER BY created_at LIMIT ?",
        [limit]).fetchall()]


def reconcile(storage_mod) -> dict[str, Any]:
    """Sweep intents that were never completed. Run at startup.

    A pending PUT whose object is present is simply marked done. A pending PUT
    whose object is absent is compensated: the intent is marked failed and the
    caller's document never became reachable, because promotion happens after the
    object is in place.
    """
    healed, orphaned = 0, 0
    for op in pending_ops():
        try:
            present = storage_mod.exists(op["bucket"], op["object_key"])
        except Exception:                                    # noqa: BLE001
            continue
        if present:
            complete_object_op(op["op_id"]); healed += 1
        else:
            fail_object_op(op["op_id"], "object absent at reconciliation")
            orphaned += 1
    if healed or orphaned:
        append("ledger.reconcile", None,
               {"healed": healed, "orphaned": orphaned},
               actor=Actor("system", "system", "reconciler"))
    return {"healed": healed, "orphaned": orphaned}


# ---------------------------------------------------------------------- erasure
def record_erasure(doc_id: str, filename: str, sha256: str, scope: str,
                   reason: str, objects_removed: int, rows_purged: int,
                   retain_filename: bool = True) -> dict[str, Any]:
    """Certified destruction, with the proof retained.

    Article 8.5 of the agreement provides for "destruction certifiee" while
    allowing an archived copy "aux fins probatoires". GDPR wants the same shape:
    erase the personal data, keep the evidence that you erased it. So the content
    goes and this row stays, carrying a certificate hash over what was destroyed
    and the chain head at the moment of destruction.

    The certificate binds to the chain head, so it cannot be presented later
    alongside a rewritten history: the head it names would no longer be reachable.

    `retain_filename=False` stores only a hash of the name, for the case where the
    file name is itself personal data.
    """
    a = CURRENT_ACTOR.get()
    eid = uuid.uuid4().hex
    shown = filename if retain_filename else "sha256:" + hashlib.sha256(
        filename.encode("utf-8")).hexdigest()[:32]
    with tx() as con:
        head = con.execute(
            "SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        head_hash = head["hash"] if head else GENESIS
        ts = _utcnow()
        cert = hashlib.sha256("|".join([
            eid, doc_id, shown, sha256 or "", str(objects_removed),
            str(rows_purged), ts, head_hash]).encode("utf-8")).hexdigest()
        con.execute(
            """INSERT INTO erasure (erasure_id, doc_id, filename, sha256, scope,
                   reason, requested_by, requested_at, completed_at,
                   objects_removed, rows_purged, certificate)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            [eid, doc_id, shown, sha256 or None, scope, reason, a.label, ts, ts,
             objects_removed, rows_purged, cert])
        append("document.erased", doc_id,
               {"filename": shown, "reason": reason,
                "objects_removed": objects_removed, "rows_purged": rows_purged,
                "certificate": cert, "chain_head_at_erasure": head_hash},
               outcome="erased")
    return {"erasure_id": eid, "doc_id": doc_id, "certificate": cert,
            "objects_removed": objects_removed, "rows_purged": rows_purged,
            "erased_by": a.label, "at": ts}


def erasures(limit: int = 200) -> list[dict[str, Any]]:
    return [dict(r) for r in connect().execute(
        "SELECT * FROM erasure ORDER BY requested_at DESC LIMIT ?",
        [limit]).fetchall()]


# -------------------------------------------------------------------- queries
def entries(limit: int = 50, action_prefix: str = "", doc_id: str = "",
            actor_id: str = "", scope: str = "", since: str = "") -> list[dict]:
    """The 72 hour question: what was touched, by whom, in which partition, since
    when. Every filter here exists because the breach notification clause needs
    it answerable without a scan of prose."""
    sql = ["SELECT * FROM audit_log WHERE 1=1"]
    p: list[Any] = []
    if action_prefix:
        sql.append("AND action LIKE ?"); p.append(f"{action_prefix}%")
    if doc_id:
        sql.append("AND doc_id = ?"); p.append(doc_id)
    if actor_id:
        sql.append("AND actor_id = ?"); p.append(actor_id)
    if scope:
        sql.append("AND scope = ?"); p.append(scope)
    if since:
        sql.append("AND ts >= ?"); p.append(since)
    sql.append("ORDER BY seq DESC LIMIT ?"); p.append(min(int(limit), 1000))
    return [dict(r) for r in connect().execute(" ".join(sql), p).fetchall()]


def stats() -> dict[str, Any]:
    con = connect()
    one = lambda q: con.execute(q).fetchone()[0]                    # noqa: E731
    return {
        "entries": one("SELECT count(*) FROM audit_log"),
        "actors": one("SELECT count(DISTINCT actor_id) FROM audit_log"),
        "scopes": one("SELECT count(DISTINCT scope) FROM audit_log"),
        "exclusions": one("SELECT count(*) FROM doc_exclusion WHERE excluded=1"),
        "object_ops_pending": one("SELECT count(*) FROM object_op WHERE state='pending'"),
        "object_ops_failed": one("SELECT count(*) FROM object_op WHERE state='failed'"),
        "erasures": one("SELECT count(*) FROM erasure"),
        "path": LEDGER_PATH,
    }


def record_incident(what: str, detail: dict) -> dict[str, Any]:
    """Write an integrity incident into the chain.

    Destroyed evidence cannot be restored, and reconstructing it would be
    forgery: a certificate re-issued after the fact asserts something nobody
    witnessed. What you can do is record the loss, in the chain, so a reader
    later encounters the gap with an explanation attached rather than a silence.
    """
    h = append("integrity.incident", None, {"what": what, **detail},
               outcome="incident", actor=Actor("system", "system", "integrity"))
    return {"recorded": True, "hash": h, "what": what}


# ------------------------------------------------------------------- migration
def import_v1_chain(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Import the DuckDB chain, hashes untouched.

    Each row keeps `chain_version = 1` and its original hash, so verification
    replays the original payload formula and the imported history remains exactly
    as it was written. The next native append chains onto the last imported hash,
    so there is one continuous chain with two payload formats in it rather than
    two chains or a rewritten one.
    """
    if not rows:
        return {"imported": 0, "skipped": "no source rows"}
    con = connect()
    if con.execute("SELECT count(*) FROM audit_log").fetchone()[0]:
        return {"imported": 0, "skipped": "ledger already has entries"}
    kind_of = {"claude": "assistant", "oauth": "system", "pipeline": "pipeline"}
    with tx() as c:
        for r in sorted(rows, key=lambda x: x["seq"]):
            ts = r["ts"]
            ts = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
            actor = r["actor"] or "system"
            c.execute(
                """INSERT INTO audit_log (seq, ts, chain_version, actor_kind,
                       actor_id, actor_label, session_id, scope, action, doc_id,
                       detail, outcome, prev_hash, hash)
                   VALUES (?,?,?,?,?,?,NULL,'Group',?,?,?,?,?,?)""",
                [r["seq"], ts, CHAIN_V1, kind_of.get(actor, "user"), actor, actor,
                 r["action"], r["doc_id"], r["detail"], r["outcome"],
                 r["prev_hash"], r["hash"]])
        c.execute("INSERT OR REPLACE INTO meta VALUES ('v1_imported_at', ?)",
                  [_utcnow()])
    v = verify_chain()
    return {"imported": len(rows), "verified": v}


def attach_sql(alias: str = "ledger") -> str:
    """How DuckDB reads this file. READ_ONLY is not optional: a read write attach
    takes DuckDB's own lock on the ledger and puts the single writer problem
    straight back."""
    return f"ATTACH '{LEDGER_PATH}' AS {alias} (TYPE sqlite, READ_ONLY)"
