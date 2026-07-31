"""DuckDB schema, access and the hash chained audit log.

One process owns the DuckDB file (DuckDB is single writer), so every call goes
through a module level lock. Reads and writes are short.

The audit log is hash chained: each row carries the hash of its predecessor, so
tampering is detectable by recomputation rather than merely prevented by policy.
That is portable across storage backends and demonstrable to an auditor.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from . import config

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

CREATE TABLE IF NOT EXISTS doc_exclusions (
    doc_id          VARCHAR PRIMARY KEY,
    excluded        BOOLEAN,
    reason          VARCHAR,
    actor           VARCHAR,
    changed_at      TIMESTAMP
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
        return _CON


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
def audit(action: str, actor: str, doc_id: str | None = None,
          detail: Any = None, outcome: str = "ok") -> str:
    """Append a hash chained audit entry. Returns the new head hash.

    Called BEFORE a governed answer is returned. If this raises, the caller must
    fail the request: no log, no answer.
    """
    with _LOCK:
        con = connect()
        row = con.execute(
            "SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        seq = (row[0] + 1) if row else 1
        prev_hash = row[1] if row else GENESIS
        ts = _utcnow()
        detail_s = detail if isinstance(detail, str) else json.dumps(
            detail, ensure_ascii=False, default=str, sort_keys=True)
        payload = "|".join([str(seq), ts.isoformat(), actor, action,
                            doc_id or "", detail_s, outcome, prev_hash])
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        con.execute(
            "INSERT INTO audit_log VALUES (?,?,?,?,?,?,?,?,?)",
            [seq, ts, actor, action, doc_id, detail_s, outcome, prev_hash, digest])
        return digest


def verify_audit_chain() -> dict[str, Any]:
    """Recompute the whole chain. This is the property that makes the log evidence."""
    rows = q("SELECT * FROM audit_log ORDER BY seq")
    prev = GENESIS
    for r in rows:
        payload = "|".join([str(r["seq"]), r["ts"].isoformat(), r["actor"],
                            r["action"], r["doc_id"] or "", r["detail"],
                            r["outcome"], prev])
        expect = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        if expect != r["hash"] or r["prev_hash"] != prev:
            return {"intact": False, "broken_at_seq": r["seq"], "entries": len(rows)}
        prev = r["hash"]
    return {"intact": True, "entries": len(rows), "head": prev}
