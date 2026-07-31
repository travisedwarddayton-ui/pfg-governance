"""Embeddings and semantic search, inside DuckDB.

MY CALL FOR POC LEVEL: yes, include them, but do not add a service for them.

Reasoning. "Query anything" over a document corpus needs semantic retrieval, not
just SQL LIKE: asking about "member retention" should find a document that says
"churn" and never uses the word retention. That is the difference between a demo
that impresses and one that does not.

But it must not cost a second container or a second GPU:
  * vectors live in DuckDB, searched with the `vss` extension, so no vector DB
  * embeddings come from an OpenAI compatible endpoint you already run, so no
    torch on CPU inside the image (which would breach the always GPU rule)
  * if no endpoint is configured the system degrades to keyword search and SAYS
    SO in the response, rather than silently returning worse results
"""
from __future__ import annotations

from typing import Any

from openai import OpenAI

from . import config, db

_CLIENT: OpenAI | None = None
_DIM: int | None = None

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS chunk_vectors (
    chunk_id  VARCHAR PRIMARY KEY,
    doc_id    VARCHAR,
    seq       INTEGER,
    dim       INTEGER,
    vec       FLOAT[]
);
"""


def ensure_schema() -> None:
    db.execute(SCHEMA_SQL.strip())
    try:
        db.execute("INSTALL vss; LOAD vss;")
    except Exception:                                    # noqa: BLE001
        pass                                             # cosine falls back to SQL


def client() -> OpenAI:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = OpenAI(base_url=config.EMBED_BASE_URL or config.LLM_BASE_URL,
                         api_key=config.LLM_API_KEY, timeout=90)
    return _CLIENT


def available() -> bool:
    if not config.ENABLE_EMBEDDINGS:
        return False
    try:
        client().embeddings.create(model=config.EMBED_MODEL, input=["ping"])
        return True
    except Exception:                                    # noqa: BLE001
        return False


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    out: list[list[float]] = []
    for i in range(0, len(texts), config.EMBED_BATCH):
        batch = [t[:config.EMBED_MAX_CHARS] for t in texts[i:i + config.EMBED_BATCH]]
        resp = client().embeddings.create(model=config.EMBED_MODEL, input=batch)
        out.extend(d.embedding for d in resp.data)
    return out


def index_document(doc_id: str) -> int:
    """Embed every chunk of one document. Returns the number indexed."""
    ensure_schema()
    if not config.ENABLE_EMBEDDINGS:
        return 0
    chunks = db.q("SELECT chunk_id, seq, text FROM doc_chunks WHERE doc_id = ? ORDER BY seq",
                  [doc_id])
    if not chunks:
        return 0
    try:
        vecs = embed_texts([c["text"] for c in chunks])
    except Exception:                                    # noqa: BLE001
        return 0
    db.execute("DELETE FROM chunk_vectors WHERE doc_id = ?", [doc_id])
    for c, v in zip(chunks, vecs):
        db.execute("INSERT INTO chunk_vectors VALUES (?,?,?,?,?)",
                   [c["chunk_id"], doc_id, c["seq"], len(v), v])
    return len(vecs)


def search(query: str, limit: int = 10) -> dict[str, Any]:
    """Semantic search across governed chunks only.

    Joins v_content, so anything a policy denies or holds, and anything above
    the raw text gate, is already excluded before similarity is computed.
    """
    ensure_schema()
    if not config.ENABLE_EMBEDDINGS:
        return {"mode": "disabled", "results": []}
    try:
        qv = embed_texts([query])[0]
    except Exception as exc:                             # noqa: BLE001
        return {"mode": "unavailable", "error": str(exc)[:200], "results": []}

    try:
        rows = db.q(
            """SELECT v.doc_id, v.chunk_id, v.seq,
                      array_cosine_similarity(v.vec, ?::FLOAT[]) AS score,
                      c.filename, c.modality, c.brand, c.sensitivity, c.text
               FROM chunk_vectors v
               JOIN v_content c ON c.doc_id = v.doc_id AND c.seq = v.seq
               ORDER BY score DESC
               LIMIT ?""", [qv, int(limit)])
        return {"mode": "semantic", "model": config.EMBED_MODEL, "results": rows}
    except Exception as exc:                             # noqa: BLE001
        return {"mode": "error", "error": str(exc)[:300], "results": []}


def stats() -> dict[str, Any]:
    ensure_schema()
    return {
        "enabled": config.ENABLE_EMBEDDINGS,
        "model": config.EMBED_MODEL,
        "vectors": db.q("SELECT count(*) AS n FROM chunk_vectors")[0]["n"],
        "documents_indexed": db.q(
            "SELECT count(DISTINCT doc_id) AS n FROM chunk_vectors")[0]["n"],
    }
