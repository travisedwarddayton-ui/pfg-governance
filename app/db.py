"""DuckDB: the ANALYTICAL half. Derived, rebuildable, and no longer the system
of record.

The rule that decides what lives where: **anything non deterministic or paid for
belongs in the ledger; anything deterministic and recomputable belongs here.**
Chunks can be re extracted, entities and classifications cost a model call, so
the first stay here and the second are evidence.

The audit chain moved to `ledger.py` and this module now delegates to it. It had
to move. The append was a read modify write serialised by a `threading.RLock`,
which is process local, so a second worker would have forked the chain silently.
See the header of `ledger.py`.

DuckDB still owns one connection behind a lock because DuckDB is single writer
per process. That is now acceptable: the writes it takes are bulk derived data,
and evidence no longer waits behind an analytical scan.

The ledger is ATTACHed READ_ONLY, so governed views join live decisions with no
ETL. Read write would take DuckDB's own lock on the ledger file and undo the
entire point.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from . import config, ledger

_LOCK = threading.RLock()
_CON: duckdb.DuckDBPyConnection | None = None

GENESIS = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id          VARCHAR PRIMARY KEY,
    filename        VARCHAR,
    content_type    VARCHAR,
    modality        VARCHAR,
    extension       VARCHAR,
    size_bytes      BIGINT,
    sha256          VARCHAR,
    bucket          VARCHAR,
    object_key      VARCHAR,
    brand           VARCHAR,
    uploaded_by     VARCHAR,
    uploaded_at     TIMESTAMP,
    processed_at    TIMESTAMP,
    status          VARCHAR,
    error           VARCHAR
);

CREATE TABLE IF NOT EXISTS doc_technical (
    doc_id          VARCHAR,
    key             VARCHAR,
    value           VARCHAR
);

CREATE TABLE IF NOT EXISTS doc_chunks (
    chunk_id        VARCHAR PRIMARY KEY,
    doc_id          VARCHAR,
    seq             INTEGER,
    text            VARCHAR,
    n_chars         INTEGER
);

CREATE TABLE IF NOT EXISTS doc_classification (
    doc_id                  VARCHAR PRIMARY KEY,
    sensitivity             VARCHAR,
    contains_personal_data  BOOLEAN,
    personal_data_types     VARCHAR,
    business_category       VARCHAR,
    summary                 VARCHAR,
    language                VARCHAR,
    model                   VARCHAR,
    classified_at           TIMESTAMP
);

CREATE TABLE IF NOT EXISTS doc_entities (
    doc_id          VARCHAR,
    entity_type     VARCHAR,
    entity_value    VARCHAR,
    mentions        INTEGER
);

CREATE TABLE IF NOT EXISTS audit_log (
    seq             BIGINT,
    ts              TIMESTAMP,
    actor           VARCHAR,
    action          VARCHAR,
    doc_id          VARCHAR,
    detail          VARCHAR,
    outcome         VARCHAR,
    prev_hash       VARCHAR,
    hash            VARCHAR
);
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def connect() -> duckdb.DuckDBPyConnection:
    global _CON
    with _LOCK:
        if _CON is None:
            Path(config.DUCKDB_PATH).parent.mkdir(parents=True, exist_ok=True)
            _CON = duckdb.connect(config.DUCKDB_PATH)
            _CON.execute("INSTALL json; LOAD json;")
            for stmt in SCHEMA.strip().split(";\n\n"):
                if stmt.strip():
                    _CON.execute(stmt)
            _attach_ledger(_CON)
        return _CON


def _attach_ledger(con: duckdb.DuckDBPyConnection) -> None:
    """Mount the ledger so the governed views can join live decisions.

    Verified behaviour: a view defined over the attached ledger reflects writes
    made by another connection immediately, in both directions, with no re attach
    and no staleness. That is what makes the split a boundary rather than a copy.
    """
    ledger.connect()                       # create the file and its schema first
    try:
        con.execute("INSTALL sqlite; LOAD sqlite;")
        con.execute(ledger.attach_sql("ledger"))
    except Exception as exc:               # noqa: BLE001
        # Fail loudly rather than silently serving views that cannot see
        # exclusions. A governance view that quietly stops filtering is worse
        # than one that errors.
        raise RuntimeError(f"could not attach the ledger: {exc}") from exc


def q(sql: str, params: list | None = None) -> list[dict[str, Any]]:
    """Query returning a list of dicts."""
    with _LOCK:
        con = connect()
        cur = con.execute(sql, params or [])
        cols = [d[0] for d in cur.description] if cur.description else []
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def execute(sql: str, params: list | None = None) -> None:
    with _LOCK:
        connect().execute(sql, params or [])


# --------------------------------------------------------------- audit logging
_KIND = {"claude": "assistant", "oauth": "system", "pipeline": "pipeline",
         "ui": "user", "admin": "user", "system": "system"}


def audit(action: str, actor: str, doc_id: str | None = None,
          detail: Any = None, outcome: str = "ok") -> str:
    """Append a chained audit entry to the LEDGER. Returns the new head hash.

    Kept at this call site so the forty odd existing callers did not have to
    change. The `actor` string is now a fallback: when a real identity has been
    established for the request, that wins, because the contract requires
    nominative access control and a hardcoded literal is not a name.
    """
    a = ledger.CURRENT_ACTOR.get()
    if a.id == "system" and actor:
        a = ledger.Actor(kind=_KIND.get(actor, "user"), id=actor, label=actor,
                         scope=a.scope)
    return ledger.append(action, doc_id, detail, outcome, actor=a)


def verify_audit_chain() -> dict[str, Any]:
    """Recompute the whole chain. This is the property that makes the log evidence."""
    return ledger.verify_chain()


def migrate_audit_to_ledger() -> dict[str, Any]:
    """One time move of the DuckDB chain into the ledger, hashes untouched.

    The DuckDB table is left in place as the origin of the import. Nothing reads
    it afterwards; `v_audit` points at the attached ledger.
    """
    try:
        rows = q("SELECT * FROM audit_log ORDER BY seq")
    except Exception:                                       # noqa: BLE001
        rows = []
    return ledger.import_v1_chain(rows)
