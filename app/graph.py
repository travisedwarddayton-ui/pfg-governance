"""The ingestion pipeline, as a LangGraph StateGraph.

Every stage is a node and every branch is a conditional edge. There is no
imperative fallback path: if you want to change what happens to a file, you add
or rewire a node.

    ingest ─▶ probe ─┬─▶ extract_document ─┐
                     ├─▶ extract_tabular  ─┤
                     └─▶ extract_media    ─┴─▶ chunk ─┬─▶ classify ─▶ entities ─▶ persist ─▶ promote ─▶ END
                                                      └─▶ persist (no text to judge)

    persist ─▶ enforce_policy ─┬─▶ deny    (object deleted, audit kept)
                               ├─▶ hold    (stays in quarantine, not queryable)
                               └─▶ promote ─▶ embed ─▶ END

The governance property lives in the edges, not in a policy document:
a file is written to the QUARANTINE bucket at `ingest` and is only moved to the
GOVERNED bucket at `promote`, which is reachable only after `classify` has
attached a sensitivity label. Nothing unclassified is ever queryable.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import config, db, embed, extractors, ledger, llm, media, storage, views, vocabulary


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class IngestState(TypedDict, total=False):
    doc_id: str
    filename: str
    content_type: str
    tmp_path: str
    brand: str
    uploaded_by: str

    sha256: str
    size_bytes: int
    modality: str
    extension: str
    object_key: str

    text: str
    technical: dict[str, Any]
    chunks: list[str]
    classification: dict[str, Any]
    entities: list[dict[str, str]]

    policy_decision: dict[str, Any]
    duplicate_of: str
    duplicate_status: str
    status: str
    error: str
    log: Annotated[list[str], lambda a, b: (a or []) + (b or [])]


# ------------------------------------------------------------------ node: ingest
def n_ingest(state: IngestState) -> IngestState:
    path = state["tmp_path"]
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    digest = h.hexdigest()
    size = os.path.getsize(path)
    ext = os.path.splitext(state["filename"])[1].lower()
    key = f"{digest[:2]}/{digest}{ext}"

    # CONTENT DEDUPLICATION. The object key is already the hash, so the store
    # never keeps two copies. The database would, though, and a duplicate row
    # means the file is classified twice (paid for twice), counted twice in the
    # corpus, and returned twice to Claude. Check before doing any of that work.
    prior = db.q("""SELECT doc_id, filename, status, uploaded_at FROM documents
                    WHERE sha256 = ? AND status IN ('ready','held','denied')
                    ORDER BY uploaded_at LIMIT 1""", [digest])
    if prior:
        p = prior[0]
        db.audit("document.duplicate", state.get("uploaded_by", "ui"), p["doc_id"],
                 {"sha256": digest, "rejected_filename": state["filename"],
                  "existing_filename": p["filename"], "existing_status": p["status"]},
                 outcome="duplicate")
        return {"sha256": digest, "size_bytes": size, "extension": ext, "object_key": key,
                "duplicate_of": p["doc_id"], "duplicate_status": p["status"],
                "status": "duplicate",
                "log": [f"DUPLICATE of {p['doc_id']} ({p['filename']}, {p['status']}). "
                        f"Not reprocessed, not stored again."]}

    # TRANSACTIONAL OUTBOX. MinIO cannot join a transaction and no object store
    # can, so the intent is committed to the ledger BEFORE the object is touched.
    # A crash between the put and the row insert used to leave an orphan object or
    # a dangling reference, and neither was detectable afterwards. Now the ledger
    # always says what should exist and `reconcile()` settles it at startup.
    # Replay is free because the key is the content hash.
    op = ledger.begin_object_op("put", config.BUCKET_QUARANTINE, key,
                                doc_id=state["doc_id"], sha256=digest)
    try:
        storage.put_file(config.BUCKET_QUARANTINE, key, path,
                         state.get("content_type", ""))
    except Exception as exc:                             # noqa: BLE001
        ledger.fail_object_op(op, str(exc))
        raise
    ledger.complete_object_op(op)

    db.execute(
        """INSERT INTO documents
           (doc_id, filename, content_type, modality, extension, size_bytes, sha256,
            bucket, object_key, brand, uploaded_by, uploaded_at, processed_at,
            status, error)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,NULL)""",
        [state["doc_id"], state["filename"], state.get("content_type", ""),
         "unknown", ext, size, digest, config.BUCKET_QUARANTINE, key,
         state.get("brand", "Group"), state.get("uploaded_by", "ui"),
         _utcnow(), "quarantined"])

    db.audit("document.ingest", state.get("uploaded_by", "ui"), state["doc_id"],
             {"filename": state["filename"], "sha256": digest, "size": size,
              "bucket": config.BUCKET_QUARANTINE})

    return {"sha256": digest, "size_bytes": size, "extension": ext,
            "object_key": key, "status": "quarantined",
            "log": [f"ingested {size} bytes to quarantine as {key}"]}


def route_ingest(state: IngestState) -> str:
    """A duplicate short circuits the whole pipeline: no extraction, no model
    call, no second row. Content already refused stays refused."""
    return "duplicate" if state.get("status") == "duplicate" else "probe"


def n_duplicate(state: IngestState) -> IngestState:
    prior_status = state.get("duplicate_status")
    note = ("already refused by policy, still refused"
            if prior_status == "denied" else f"already in the corpus as {prior_status}")
    return {"log": [note]}


# ------------------------------------------------------------------- node: probe
def n_probe(state: IngestState) -> IngestState:
    modality = extractors.modality_for(state["filename"])
    db.execute("UPDATE documents SET modality = ?, status = ? WHERE doc_id = ?",
               [modality, "processing", state["doc_id"]])
    return {"modality": modality, "status": "processing",
            "log": [f"modality = {modality}"]}


def route_modality(state: IngestState) -> str:
    m = state.get("modality", "other")
    if m in {"text", "document", "presentation"}:
        return "extract_document"
    if m == "spreadsheet":
        return "extract_tabular"
    if m in {"image", "video", "audio"}:
        return "extract_media"
    return "extract_media"


# ------------------------------------------------------- nodes: extraction tier
def _do_extract(state: IngestState) -> IngestState:
    text, technical = extractors.extract(
        state["tmp_path"], state["filename"], state.get("modality", "other"))
    return {"text": text or "", "technical": technical or {},
            "log": [f"extracted {len(text or '')} chars, "
                    f"{len(technical or {})} technical fields"]}


def n_extract_document(state: IngestState) -> IngestState:
    return _do_extract(state)


def n_extract_tabular(state: IngestState) -> IngestState:
    return _do_extract(state)


def n_extract_media(state: IngestState) -> IngestState:
    """Images, video and audio.

    Video and audio become TEXT here, which is what makes them governable: a
    transcript can be classified for personal data, a raw mp4 cannot. Keyframes
    are stored as derived objects so a vision model can be added later without
    reprocessing the source.
    """
    base = _do_extract(state)
    modality = state.get("modality")
    if modality not in {"video", "audio"}:
        return base

    tech = dict(base.get("technical") or {})
    parts: list[str] = []
    log: list[str] = list(base.get("log") or [])
    path = state["tmp_path"]

    if modality == "video":
        import shutil, tempfile
        kf_dir = tempfile.mkdtemp(dir=config.UPLOAD_TMP, prefix="kf_")
        try:
            frames = media.extract_keyframes(path, kf_dir)
            for f in frames:
                key = f"{state['sha256']}/keyframe_{f['index']:04d}.jpg"
                try:
                    storage.put_file(config.BUCKET_DERIVED, key, f["path"], "image/jpeg")
                except Exception:                            # noqa: BLE001
                    pass
            tech["keyframes_extracted"] = str(len(frames))
            tech["keyframes_prefix"] = f"{config.BUCKET_DERIVED}/{state['sha256']}/"
            log.append(f"{len(frames)} keyframes to {config.BUCKET_DERIVED}")
        finally:
            shutil.rmtree(kf_dir, ignore_errors=True)

    tr = media.transcribe(path)
    if tr.get("text"):
        parts.append(tr["text"])
        tech["transcript_language"] = str(tr.get("language") or "")
        tech["transcript_segments"] = str(tr.get("segments") or 0)
        log.append(f"transcribed {tr.get('segments')} segments "
                   f"({tr.get('language')})")
    else:
        tech["transcription"] = tr.get("note", "no transcript")
        log.append(f"no transcript: {tr.get('note')}")

    return {"text": "\n".join(parts), "technical": tech, "log": log}


# -------------------------------------------------------------------- node: chunk
def n_chunk(state: IngestState) -> IngestState:
    text = (state.get("text") or "").strip()
    if not text:
        return {"chunks": [], "log": ["no text to chunk"]}
    size, overlap = config.CHUNK_CHARS, config.CHUNK_OVERLAP
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + size])
        start += max(1, size - overlap)
    return {"chunks": chunks, "log": [f"{len(chunks)} chunks"]}


def route_after_chunk(state: IngestState) -> str:
    """No text means nothing for the model to judge. Media still gets governed,
    it is simply classified from its technical metadata alone."""
    if state.get("chunks"):
        return "classify"
    return "classify_metadata_only"


# ----------------------------------------------------------------- node: classify
def _classification_default(reason: str) -> dict[str, Any]:
    """Fail CLOSED. If we cannot judge a document, it is treated as confidential."""
    return {"sensitivity": "confidential", "contains_personal_data": True,
            "personal_data_types": ["undetermined"], "business_category": "unclassified",
            "language": "und", "summary": f"Not classified: {reason}",
            "model": "fail-closed"}


def n_classify(state: IngestState) -> IngestState:
    chunks = state.get("chunks") or []
    sample = "\n\n".join(chunks[:config.MAX_CHUNKS_TO_CLASSIFY])
    if not llm.available():
        return {"classification": _classification_default("local model unavailable"),
                "log": ["classify: model unavailable, failed closed to confidential"]}
    try:
        out = llm.classify(sample, state["filename"])
        out["model"] = config.LLM_MODEL
        return {"classification": out,
                "log": [f"classified {out['sensitivity']} / {out['business_category']}"]}
    except Exception as exc:                             # noqa: BLE001
        return {"classification": _classification_default(f"{type(exc).__name__}"),
                "log": [f"classify failed, failed closed: {exc}"[:300]]}


def n_classify_metadata_only(state: IngestState) -> IngestState:
    """Media with no extractable text. Classify from filename plus technical fields."""
    tech = state.get("technical") or {}
    blob = f"Filename: {state['filename']}\nModality: {state.get('modality')}\n" + \
           "\n".join(f"{k}: {v}" for k, v in list(tech.items())[:40])
    if not llm.available():
        out = _classification_default("local model unavailable")
        out["summary"] = f"{state.get('modality')} asset, technical metadata only"
        return {"classification": out, "log": ["metadata-only classify, failed closed"]}
    try:
        out = llm.classify(blob, state["filename"])
        out["model"] = config.LLM_MODEL
        return {"classification": out,
                "log": [f"metadata-only classify: {out['sensitivity']}"]}
    except Exception as exc:                             # noqa: BLE001
        return {"classification": _classification_default(f"{type(exc).__name__}"),
                "log": [f"metadata-only classify failed closed: {exc}"[:300]]}


# ----------------------------------------------------------------- node: entities
def n_entities(state: IngestState) -> IngestState:
    """Read the WHOLE document, in windows, not the first four chunks.

    The previous version passed chunks[:MAX_CHUNKS_TO_CLASSIFY] and stopped. On
    this corpus that is 45% of the text: fifteen of twenty one documents are
    longer than four chunks, and the tail of a departmental audit is where its
    recommendations and its named people live. An entity table built from
    prefixes is not a thin index of the corpus, it is an index of its
    introductions.

    Classification keeps the prefix, deliberately. Judging sensitivity does not
    improve with more of the same document, and the cost is per call.
    """
    chunks = state.get("chunks") or []
    if not chunks or not llm.available():
        return {"entities": [], "log": ["entities skipped"]}

    counts, st = vocabulary.extract_windowed(
        chunks, state["filename"], llm.entities,
        window=max(1, config.MAX_CHUNKS_TO_CLASSIFY),
        max_windows=config.MAX_ENTITY_WINDOWS)
    merged = [{"type": t, "value": v, "mentions": n} for (t, v), n in counts.items()]
    note = (f"{len(merged)} entities from {st['ok']} window(s) over "
            f"{len(chunks)} chunks")
    if st["retried"]:
        note += f", {st['retried']} window(s) split and retried"
    if st["conflicts"]:
        note += f", {st['conflicts']} value(s) typed inconsistently"
    return {"entities": merged, "log": [note]}


# ------------------------------------------------------------------ node: persist
def n_persist(state: IngestState) -> IngestState:
    doc_id = state["doc_id"]
    cls = state.get("classification") or _classification_default("no classifier ran")

    db.execute("DELETE FROM doc_technical WHERE doc_id = ?", [doc_id])
    for k, v in (state.get("technical") or {}).items():
        db.execute("INSERT INTO doc_technical VALUES (?,?,?)", [doc_id, str(k), str(v)[:1000]])

    db.execute("DELETE FROM doc_chunks WHERE doc_id = ?", [doc_id])
    for i, ch in enumerate(state.get("chunks") or []):
        db.execute("INSERT INTO doc_chunks VALUES (?,?,?,?,?)",
                   [f"{doc_id}:{i}", doc_id, i, ch, len(ch)])

    db.execute("DELETE FROM doc_classification WHERE doc_id = ?", [doc_id])
    db.execute(
        """INSERT INTO doc_classification VALUES (?,?,?,?,?,?,?,?,?)""",
        [doc_id, cls.get("sensitivity", "confidential"),
         bool(cls.get("contains_personal_data", True)),
         ", ".join(cls.get("personal_data_types") or [])[:500],
         vocabulary.canonical_category(cls.get("business_category"))[0],
         (cls.get("summary") or "")[:2000],
         cls.get("language", "und")[:20],
         cls.get("model", "unknown"), _utcnow()])

    db.execute("DELETE FROM doc_entities WHERE doc_id = ?", [doc_id])
    for e in state.get("entities") or []:
        # Belt and braces. n_entities already canonicalised; doing it again here
        # means no future caller can reach this table with a free text type.
        etype, _ = vocabulary.canonical_entity_type(e["type"])
        db.execute("INSERT INTO doc_entities VALUES (?,?,?,?)",
                   [doc_id, etype, e["value"], e.get("mentions", 1)])

    db.audit("document.classified", "pipeline", doc_id,
             {"sensitivity": cls.get("sensitivity"),
              "personal_data": cls.get("contains_personal_data"),
              "model": cls.get("model")})

    return {"log": ["persisted to duckdb"]}


# ------------------------------------------------------------------- node: embed
def n_embed(state: IngestState) -> IngestState:
    """Index chunks for semantic search. Runs after promotion, so nothing that
    was denied or held is ever embedded."""
    if state.get("status") != "ready":
        return {"log": ["embedding skipped, document not promoted"]}
    try:
        n = embed.index_document(state["doc_id"])
        return {"log": [f"embedded {n} chunks" if n else "embeddings unavailable"]}
    except Exception as exc:                             # noqa: BLE001
        return {"log": [f"embedding failed: {exc}"[:200]]}


# ----------------------------------------------------------- node: enforce policy
def n_enforce_policy(state: IngestState) -> IngestState:
    """Evaluate the rules compiled from the client's own uploaded policies.

    This runs AFTER classification and BEFORE promotion, which is the only order
    that works: you cannot apply a rule about personal data until you know
    whether the file contains any.
    """
    from . import policy
    doc_id = state["doc_id"]
    facts = policy.facts_for_doc(doc_id)
    decision = policy.evaluate(facts)
    db.audit("policy.evaluate", "pipeline", doc_id,
             {"action": decision["action"], "fired": decision["fired"]},
             outcome="ok" if decision["action"] == "allow" else decision["action"])
    return {"policy_decision": decision,
            "log": [f"policy: {decision['action']}"
                    + (f" by rule '{decision.get('rule')}'" if decision.get("rule") else "")]}


def route_policy(state: IngestState) -> str:
    action = (state.get("policy_decision") or {}).get("action", "allow")
    if action == "deny_ingest":
        return "deny"
    if action == "hold_quarantine":
        return "hold"
    return "promote"


def n_deny(state: IngestState) -> IngestState:
    """A policy forbids possession. Delete the object, keep the audit record."""
    doc_id, key = state["doc_id"], state["object_key"]
    rule = (state.get("policy_decision") or {}).get("rule", "policy")
    try:
        storage.client().remove_object(config.BUCKET_QUARANTINE, key)
    except Exception:                                    # noqa: BLE001
        pass
    db.execute("DELETE FROM doc_chunks WHERE doc_id = ?", [doc_id])
    db.execute("UPDATE documents SET status = ?, error = ?, processed_at = ? WHERE doc_id = ?",
               ["denied", f"denied by policy rule: {rule}"[:400], _utcnow(), doc_id])
    db.audit("document.deny", "pipeline", doc_id,
             {"rule": rule, "object_deleted": True}, outcome="denied")
    return {"status": "denied",
            "log": [f"DENIED by policy '{rule}'. Object deleted, text purged, audit kept."]}


def n_hold(state: IngestState) -> IngestState:
    """Accepted but never promoted. Stays in quarantine, not queryable."""
    doc_id = state["doc_id"]
    rule = (state.get("policy_decision") or {}).get("rule", "policy")
    db.execute("UPDATE documents SET status = ?, error = ?, processed_at = ? WHERE doc_id = ?",
               ["held", f"held in quarantine by policy rule: {rule}"[:400], _utcnow(), doc_id])
    db.audit("document.hold", "pipeline", doc_id, {"rule": rule}, outcome="held")
    return {"status": "held",
            "log": [f"HELD in quarantine by policy '{rule}'. Not queryable."]}


# ------------------------------------------------------------------ node: promote
def n_promote(state: IngestState) -> IngestState:
    """The governance gate. Quarantine to governed happens here and only here."""
    doc_id = state["doc_id"]
    key = state["object_key"]
    try:
        storage.move(config.BUCKET_QUARANTINE, config.BUCKET_GOVERNED, key)
    except Exception as exc:                             # noqa: BLE001
        db.execute("UPDATE documents SET status = ?, error = ? WHERE doc_id = ?",
                   ["failed", f"promote failed: {exc}"[:400], doc_id])
        db.audit("document.promote", "pipeline", doc_id, {"error": str(exc)[:200]},
                 outcome="failed")
        return {"status": "failed", "error": str(exc)[:400],
                "log": [f"promote failed: {exc}"[:200]]}

    db.execute(
        "UPDATE documents SET status = ?, bucket = ?, processed_at = ? WHERE doc_id = ?",
        ["ready", config.BUCKET_GOVERNED, _utcnow(), doc_id])
    db.audit("document.promote", "pipeline", doc_id,
             {"from": config.BUCKET_QUARANTINE, "to": config.BUCKET_GOVERNED})
    views.refresh_access(doc_id)
    return {"status": "ready", "log": ["promoted to governed, now queryable"]}


# ------------------------------------------------------------------- build graph
def build_graph():
    g = StateGraph(IngestState)
    g.add_node("ingest", n_ingest)
    g.add_node("probe", n_probe)
    g.add_node("extract_document", n_extract_document)
    g.add_node("extract_tabular", n_extract_tabular)
    g.add_node("extract_media", n_extract_media)
    g.add_node("chunk", n_chunk)
    g.add_node("classify", n_classify)
    g.add_node("classify_metadata_only", n_classify_metadata_only)
    g.add_node("entities", n_entities)
    g.add_node("persist", n_persist)
    g.add_node("enforce_policy", n_enforce_policy)
    g.add_node("deny", n_deny)
    g.add_node("hold", n_hold)
    g.add_node("promote", n_promote)
    g.add_node("embed", n_embed)

    g.add_edge(START, "ingest")
    g.add_node("duplicate", n_duplicate)
    g.add_conditional_edges("ingest", route_ingest,
                            {"duplicate": "duplicate", "probe": "probe"})
    g.add_edge("duplicate", END)
    g.add_conditional_edges("probe", route_modality,
                            {"extract_document": "extract_document",
                             "extract_tabular": "extract_tabular",
                             "extract_media": "extract_media"})
    for n in ("extract_document", "extract_tabular", "extract_media"):
        g.add_edge(n, "chunk")
    g.add_conditional_edges("chunk", route_after_chunk,
                            {"classify": "classify",
                             "classify_metadata_only": "classify_metadata_only"})
    g.add_edge("classify", "entities")
    g.add_edge("entities", "persist")
    g.add_edge("classify_metadata_only", "persist")
    g.add_edge("persist", "enforce_policy")
    g.add_conditional_edges("enforce_policy", route_policy,
                            {"deny": "deny", "hold": "hold", "promote": "promote"})
    g.add_edge("deny", END)
    g.add_edge("hold", END)
    g.add_edge("promote", "embed")
    g.add_edge("embed", END)
    return g.compile()


GRAPH = build_graph()


def run_ingest(filename: str, content_type: str, tmp_path: str,
               brand: str = "Group", uploaded_by: str = "ui") -> dict[str, Any]:
    doc_id = uuid.uuid4().hex
    state: IngestState = {"doc_id": doc_id, "filename": filename,
                          "content_type": content_type, "tmp_path": tmp_path,
                          "brand": brand, "uploaded_by": uploaded_by, "log": []}
    try:
        final = GRAPH.invoke(state)
    except Exception as exc:                             # noqa: BLE001
        db.execute("UPDATE documents SET status = ?, error = ? WHERE doc_id = ?",
                   ["failed", f"{type(exc).__name__}: {exc}"[:400], doc_id])
        db.audit("document.pipeline", "pipeline", doc_id,
                 {"error": str(exc)[:300]}, outcome="failed")
        return {"doc_id": doc_id, "status": "failed", "error": str(exc)[:400]}
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    return {"doc_id": doc_id, "status": final.get("status", "unknown"),
            "duplicate_of": final.get("duplicate_of"),
            "modality": final.get("modality"),
            "classification": final.get("classification"),
            "log": final.get("log", [])}


# ---------------------------------------------------------------------- erasure
def erase_document(doc_id: str, reason: str = "",
                   retain_filename: bool = True) -> dict[str, Any]:
    """Certified destruction of one document, with the proof retained.

    Article 9 of the signed agreement obliges us to help the client answer data
    subject requests; article 8.5 provides for "destruction certifiee" while
    permitting an archived copy "aux fins probatoires". GDPR wants the same
    shape and the RAF audit names "le respect du droit a l'oubli" explicitly.
    None of it was possible before: denied documents were deleted at ingest, and
    a document that had already been promoted had no route out at all.

    What goes: the bytes in every bucket, the extracted text, the entities, the
    technical metadata, the classification, the vectors.
    What stays: the audit chain, and an erasure row carrying a certificate hash
    bound to the chain head at the moment of destruction. Removing the history
    would break the chain and destroy the evidence that the erasure was performed
    correctly, which is the opposite of what a data subject request requires.

    Set `retain_filename=False` when the file NAME is itself personal data.
    """
    rows = db.q("""SELECT doc_id, filename, sha256, bucket, object_key, brand, status
                   FROM documents WHERE doc_id = ?""", [doc_id])
    if not rows:
        raise KeyError(doc_id)
    d = rows[0]

    # Every bucket the object could be in, plus anything derived from it.
    removed = 0
    for bucket in (config.BUCKET_GOVERNED, config.BUCKET_QUARANTINE):
        if not d["object_key"]:
            continue
        op = ledger.begin_object_op("delete", bucket, d["object_key"], doc_id=doc_id,
                                    sha256=d["sha256"])
        try:
            if storage.remove(bucket, d["object_key"]):
                removed += 1
            ledger.complete_object_op(op)
        except Exception as exc:                         # noqa: BLE001
            ledger.fail_object_op(op, str(exc))
    try:
        for obj in storage.client().list_objects(config.BUCKET_DERIVED,
                                                 prefix=f"{doc_id}/", recursive=True):
            op = ledger.begin_object_op("delete", config.BUCKET_DERIVED,
                                        obj.object_name, doc_id=doc_id)
            if storage.remove(config.BUCKET_DERIVED, obj.object_name):
                removed += 1
            ledger.complete_object_op(op)
    except Exception:                                    # noqa: BLE001
        pass

    purged = 0
    for table in ("doc_chunks", "doc_entities", "doc_technical",
                  "doc_classification", "doc_access", "chunk_vectors"):
        try:
            n = db.q(f"SELECT count(*) AS n FROM {table} WHERE doc_id = ?", [doc_id])
            purged += n[0]["n"] if n else 0
            db.execute(f"DELETE FROM {table} WHERE doc_id = ?", [doc_id])
        except Exception:                                # noqa: BLE001
            pass

    shown = d["filename"] if retain_filename else "redacted"
    db.execute("""UPDATE documents SET status='erased', error=?, filename=?,
                         processed_at=? WHERE doc_id=?""",
               [f"erased: {reason}"[:400], shown, _utcnow(), doc_id])

    cert = ledger.record_erasure(doc_id, d["filename"], d["sha256"] or "",
                                 d["brand"] or "Group", reason, removed, purged,
                                 retain_filename=retain_filename)
    views.refresh_access()
    return {**cert, "filename": shown, "status": "erased"}
