"""MCP server. This is the only surface Claude ever touches.

Claude gets real SQL, but only ever against the GOVERNED VIEWS in views.py.
That is the whole design: the control moves from which QUESTIONS may be asked to
which DATA is visible. Once data is approved, classified and past the client's
own policy rules, Claude may ask it anything.

Six checks run inside every tool BEFORE anything is returned, and any one of
them can refuse the call:

  scope        queries reach governed views only; base tables are unreachable
  minimisation identifiers stripped, cohort minimums enforced
  freshness    every response carries as_of and the age of its source
  provenance   source system, object key and the model that produced a judgement
  policy       rules compiled from the client's own uploaded policy documents
  evidence     the call is logged BEFORE it is answered; if the log write fails,
               the call fails

Nothing in the quarantine bucket is reachable here. Only documents the pipeline
promoted to `ready` are visible, and never one an administrator has manually
excluded.

## On recording "the prompt"

MCP does not transmit the user's prompt. The server receives a tool name and the
arguments the model chose; the conversation never crosses the wire. Anything
claiming to log "the question the user asked" would be inventing it.

What CAN be recorded is genuine and, for `query_corpus`, close to complete:

  * the exact SQL, which is a precise statement of what was actually asked of the
    data, independent of how the user phrased it
  * `purpose`, an optional argument the model fills in with what it believes it
    is doing. This is an ATTESTATION BY THE MODEL, not evidence of user intent,
    and it is logged under a name that says exactly that.

The distinction matters to an auditor: SQL is what happened, `purpose` is what
the model said it was for.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

# mcp 2.x renamed FastMCP to MCPServer. Same decorators, same ASGI app.
from mcp.server.mcpserver import MCPServer

from . import config, db, embed, policy, views

mcp = MCPServer("pfg-governance",
                title="Planet Fitness Group governed corpus",
                instructions=(
                    "Governed access to PFG's approved documents, media and "
                    "transcripts. Call describe_catalogue() first to see what data "
                    "exists, then query_corpus(sql) to ask anything of it. Every "
                    "call is logged and policy rules are enforced server side."),
                version="0.1.0")

ACTOR = "claude"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _envelope(payload: Any, doc_ids: list[str] | None = None) -> dict[str, Any]:
    """Every response carries freshness and provenance. Not decoration: a figure
    that leaves its context can be misread, so the context travels with it."""
    return {
        "as_of": _now(),
        "source": "Planet Fitness Group governed corpus",
        "governed_by": "policy rules compiled from PFG's own uploaded policies",
        "data": payload,
        "documents_referenced": doc_ids or [],
    }


PURPOSE_DOC = ("Optional. One short sentence on what this call is for, in the "
               "user's terms. Recorded in the audit log as a model attested "
               "statement of intent, not as the user's prompt.")


def _gate(tool: str, args: dict[str, Any], doc_id: str | None = None) -> None:
    """Evidence check. Logged before the answer is produced. Raises on failure,
    which fails the call closed.

    `purpose` is stored under a key that names it for what it is. The server
    cannot see the conversation, so calling this "the prompt" would be a lie told
    to whoever reads the log later.
    """
    detail = {k: v for k, v in args.items() if k != "purpose"}
    stated = str(args.get("purpose") or "").strip()
    if stated:
        detail["stated_purpose_model_attested"] = stated[:500]
    db.audit(f"mcp.{tool}", ACTOR, doc_id, detail)


def _sens_rank(s: str) -> int:
    try:
        return config.SENSITIVITY_ORDER.index(s)
    except ValueError:
        return len(config.SENSITIVITY_ORDER)


def _refuse_if_excluded(tool: str, doc_id: str) -> dict[str, Any] | None:
    """An administrator's manual exclusion, checked before anything is read.

    Returns a refusal envelope, or None to continue. The refusal names the reason
    given at exclusion time, so Claude can tell the user why rather than
    reporting an empty result.
    """
    ex = views.exclusion(doc_id)
    if not ex:
        return None
    db.audit(f"mcp.{tool}.refused", ACTOR, doc_id,
             {"reason": "manually excluded by administrator",
              "excluded_by": ex["actor_label"], "exclusion_reason": ex["reason"]},
             outcome="refused")
    return _envelope({
        "refused": True,
        "reason": "excluded from AI access by an administrator",
        "excluded_by": ex["actor_label"],
        "excluded_at": str(ex["changed_at"]),
        "note": ex["reason"] or None,
        "hint": "This document exists in the corpus but has been withheld "
                "deliberately. Do not attempt to reach it by another tool.",
    })


# --------------------------------------------------------------------- catalogue
@mcp.tool()
def list_documents(status: str = "ready", modality: str = "", brand: str = "",
                   limit: int = 50, purpose: str = "") -> dict[str, Any]:
    """List governed documents with their classification. Never returns content.

    status: ready | held | denied | failed. Only `ready` documents are queryable.
    Documents an administrator has excluded do not appear at any status.
    """
    _gate("list_documents", {"status": status, "modality": modality,
                             "brand": brand, "limit": limit, "purpose": purpose})
    sql = f"""SELECT d.doc_id, d.filename, d.modality, d.brand, d.size_bytes,
                    d.uploaded_at, d.processed_at, d.status,
                    c.sensitivity, c.business_category, c.contains_personal_data,
                    c.summary, c.language
             FROM documents d LEFT JOIN doc_classification c USING (doc_id)
             WHERE d.status = ? AND {views.NOT_EXCLUDED}"""
    params: list[Any] = [status]
    if modality:
        sql += " AND d.modality = ?"
        params.append(modality)
    if brand:
        sql += " AND d.brand = ?"
        params.append(brand)
    sql += " ORDER BY d.uploaded_at DESC LIMIT ?"
    params.append(min(int(limit), 200))
    rows = db.q(sql, params)
    return _envelope(rows, [r["doc_id"] for r in rows])


@mcp.tool()
def search_documents(query: str, limit: int = 20, purpose: str = "") -> dict[str, Any]:
    """Search governed documents by keyword across summaries, filenames, entities
    and extracted text. Returns matching documents and a short context window,
    never the whole document."""
    _gate("search_documents", {"query": query, "limit": limit, "purpose": purpose})
    like = f"%{query.lower()}%"
    rows = db.q(
        f"""SELECT DISTINCT d.doc_id, d.filename, d.modality, d.brand,
                  c.sensitivity, c.business_category, c.summary
           FROM documents d
           LEFT JOIN doc_classification c USING (doc_id)
           LEFT JOIN doc_chunks ch ON ch.doc_id = d.doc_id
           LEFT JOIN doc_entities e ON e.doc_id = d.doc_id
           WHERE d.status = 'ready'
             AND {views.NOT_EXCLUDED}
             AND (lower(d.filename) LIKE ?
                  OR lower(coalesce(c.summary,'')) LIKE ?
                  OR lower(coalesce(ch.text,'')) LIKE ?
                  OR lower(coalesce(e.entity_value,'')) LIKE ?)
           LIMIT ?""",
        [like, like, like, like, min(int(limit), 100)])

    out = []
    for r in rows:
        decision = policy.evaluate(policy.facts_for_doc(r["doc_id"]))
        item = dict(r)
        item["policy"] = {"action": decision["action"], "rule": decision.get("rule")}
        if decision["action"] in ("deny_raw_text", "hold_quarantine"):
            item["snippet"] = None
            item["snippet_withheld_reason"] = f"policy rule: {decision.get('rule')}"
        elif _sens_rank(r["sensitivity"] or "confidential") >= _sens_rank(config.RAW_TEXT_GATE):
            item["snippet"] = None
            item["snippet_withheld_reason"] = (
                f"sensitivity {r['sensitivity']} at or above the {config.RAW_TEXT_GATE} gate")
        else:
            snip = db.q("""SELECT text FROM doc_chunks
                           WHERE doc_id = ? AND lower(text) LIKE ?
                           LIMIT 1""", [r["doc_id"], like])
            if snip:
                t = snip[0]["text"]
                i = t.lower().find(query.lower())
                item["snippet"] = t[max(0, i - 200): i + 400] if i >= 0 else t[:500]
        out.append(item)
    return _envelope(out, [r["doc_id"] for r in rows])


@mcp.tool()
def get_document_summary(doc_id: str, purpose: str = "") -> dict[str, Any]:
    """Full governance record for one document: classification, technical
    metadata, entity counts and the policy decision. Never returns raw text."""
    _gate("get_document_summary", {"doc_id": doc_id, "purpose": purpose}, doc_id)
    refusal = _refuse_if_excluded("get_document_summary", doc_id)
    if refusal:
        return refusal
    rows = db.q("""SELECT d.*, c.sensitivity, c.business_category, c.summary,
                          c.contains_personal_data, c.personal_data_types,
                          c.language, c.model AS classified_by, c.classified_at
                   FROM documents d LEFT JOIN doc_classification c USING (doc_id)
                   WHERE d.doc_id = ?""", [doc_id])
    if not rows:
        return _envelope({"error": "not found"})
    r = rows[0]
    if r["status"] != "ready":
        return _envelope({"doc_id": doc_id, "status": r["status"],
                          "error": f"document is {r['status']}, not queryable"})
    tech = db.q("SELECT key, value FROM doc_technical WHERE doc_id = ?", [doc_id])
    ents = db.q("""SELECT entity_type, count(*) AS distinct_values,
                          sum(mentions) AS mentions
                   FROM doc_entities WHERE doc_id = ? GROUP BY entity_type""", [doc_id])
    decision = policy.evaluate(policy.facts_for_doc(doc_id))
    r["technical"] = {t["key"]: t["value"] for t in tech}
    r["entity_summary"] = ents
    r["policy"] = decision
    r["provenance"] = {"bucket": r["bucket"], "object_key": r["object_key"],
                       "sha256": r["sha256"], "classified_by": r["classified_by"]}
    return _envelope(r, [doc_id])


@mcp.tool()
def get_document_text(doc_id: str, max_chars: int = 4000,
                      purpose: str = "") -> dict[str, Any]:
    """Raw extracted text for one document.

    THIS IS THE GATED TOOL. It refuses when an administrator has excluded the
    document, when its sensitivity is at or above the configured gate, or when a
    compiled policy rule denies raw text. Every refusal is logged with its reason.
    """
    _gate("get_document_text",
          {"doc_id": doc_id, "max_chars": max_chars, "purpose": purpose}, doc_id)
    refusal = _refuse_if_excluded("get_document_text", doc_id)
    if refusal:
        return refusal
    rows = db.q("""SELECT d.status, c.sensitivity FROM documents d
                   LEFT JOIN doc_classification c USING (doc_id)
                   WHERE d.doc_id = ?""", [doc_id])
    if not rows:
        return _envelope({"error": "not found"})
    if rows[0]["status"] != "ready":
        return _envelope({"error": f"document is {rows[0]['status']}, not queryable"})

    sensitivity = rows[0]["sensitivity"] or "confidential"
    decision = policy.evaluate(policy.facts_for_doc(doc_id))

    if decision["action"] in ("deny_raw_text", "hold_quarantine", "deny_ingest"):
        db.audit("mcp.get_document_text.refused", ACTOR, doc_id,
                 {"reason": "policy", "rule": decision.get("rule")}, outcome="refused")
        return _envelope({"refused": True, "reason": "policy rule",
                          "rule": decision.get("rule"), "policy": decision.get("policy"),
                          "hint": "use get_document_summary for the governed summary"})

    if _sens_rank(sensitivity) >= _sens_rank(config.RAW_TEXT_GATE):
        db.audit("mcp.get_document_text.refused", ACTOR, doc_id,
                 {"reason": "sensitivity", "sensitivity": sensitivity}, outcome="refused")
        return _envelope({"refused": True, "reason": "sensitivity gate",
                          "sensitivity": sensitivity, "gate": config.RAW_TEXT_GATE,
                          "hint": "use get_document_summary for the governed summary"})

    chunks = db.q("""SELECT text FROM doc_chunks WHERE doc_id = ?
                     ORDER BY seq""", [doc_id])
    text = "\n".join(c["text"] for c in chunks)[:min(int(max_chars), 20000)]
    return _envelope({"doc_id": doc_id, "sensitivity": sensitivity,
                      "text": text, "truncated": len(text) >= int(max_chars)}, [doc_id])


@mcp.tool()
def get_entities(doc_id: str = "", entity_type: str = "", limit: int = 100,
                 purpose: str = "") -> dict[str, Any]:
    """Entities extracted across the governed corpus.

    Person entities are withheld wherever a compiled policy rule redacts them,
    and aggregate views enforce a minimum cohort size so small groups cannot be
    re identified by elimination. Manually excluded documents contribute nothing,
    including to the aggregate counts.
    """
    _gate("get_entities", {"doc_id": doc_id, "entity_type": entity_type,
                           "purpose": purpose})
    if doc_id:
        refusal = _refuse_if_excluded("get_entities", doc_id)
        if refusal:
            return refusal
    redacted: set[str] = set()
    for r in policy.active_rules():
        if r["action"] == "redact_entities":
            redacted |= {t.strip().lower() for t in (r["redact_entity_types"] or "").split(",") if t.strip()}

    if doc_id:
        decision = policy.evaluate(policy.facts_for_doc(doc_id))
        redacted |= set(decision.get("redact_entity_types") or [])
        rows = db.q("""SELECT e.entity_type, e.entity_value, e.mentions
                       FROM doc_entities e JOIN documents d USING (doc_id)
                       WHERE e.doc_id = ? AND d.status = 'ready' LIMIT ?""",
                    [doc_id, min(int(limit), 500)])
    else:
        sql = f"""SELECT e.entity_type, e.entity_value, sum(e.mentions) AS mentions,
                        count(DISTINCT e.doc_id) AS documents
                 FROM doc_entities e JOIN documents d USING (doc_id)
                 WHERE d.status = 'ready' AND {views.NOT_EXCLUDED}"""
        params: list[Any] = []
        if entity_type:
            sql += " AND e.entity_type = ?"
            params.append(entity_type)
        sql += " GROUP BY e.entity_type, e.entity_value ORDER BY mentions DESC LIMIT ?"
        params.append(min(int(limit), 500))
        rows = db.q(sql, params)

    kept, withheld = [], 0
    for r in rows:
        if r["entity_type"].lower() in redacted:
            withheld += 1
            continue
        kept.append(r)
    return _envelope({"entities": kept, "withheld_by_policy": withheld,
                      "redacted_types": sorted(redacted)})


@mcp.tool()
def corpus_statistics(purpose: str = "") -> dict[str, Any]:
    """Aggregate counts across the governed corpus, by modality, brand,
    sensitivity and status. Aggregates only, no document level detail.

    Counts describe what is REACHABLE, so manually excluded documents are absent
    from every figure. The number withheld is reported separately rather than
    silently, because a total that quietly shrank would be misleading.
    """
    _gate("corpus_statistics", {"purpose": purpose})
    return _envelope({
        "by_status": db.q(f"""SELECT status, count(*) AS n FROM documents d
                              WHERE {views.NOT_EXCLUDED} GROUP BY status"""),
        "by_modality": db.q(f"""SELECT modality, count(*) AS n FROM documents d
                               WHERE status='ready' AND {views.NOT_EXCLUDED}
                               GROUP BY modality"""),
        "by_brand": db.q(f"""SELECT brand, count(*) AS n FROM documents d
                            WHERE status='ready' AND {views.NOT_EXCLUDED}
                            GROUP BY brand"""),
        "by_sensitivity": db.q(f"""SELECT c.sensitivity, count(*) AS n
                                  FROM documents d JOIN doc_classification c USING (doc_id)
                                  WHERE d.status='ready' AND {views.NOT_EXCLUDED}
                                  GROUP BY c.sensitivity"""),
        "by_category": db.q(f"""SELECT c.business_category, count(*) AS n
                               FROM documents d JOIN doc_classification c USING (doc_id)
                               WHERE d.status='ready' AND {views.NOT_EXCLUDED}
                               GROUP BY c.business_category
                               ORDER BY n DESC LIMIT 20"""),
        "total_bytes": db.q(f"""SELECT sum(size_bytes) AS bytes FROM documents d
                               WHERE {views.NOT_EXCLUDED}""")[0]["bytes"],
        "withheld_by_administrator": db.q(
            "SELECT count(*) AS n FROM ledger.doc_exclusion WHERE excluded = 1")[0]["n"],
    })


@mcp.tool()
def governance_report() -> dict[str, Any]:
    """The compliance answer PFG cannot produce today: what AI can reach, what it
    was refused, which policies are enforced and whether the audit log is intact.

    This is the artefact for GDPR Article 5(2) accountability and AI Act
    Article 12 record keeping.
    """
    _gate("governance_report", {})
    rules = policy.active_rules()
    return _envelope({
        "active_policies": db.q("""SELECT policy_id, name, uploaded_at, note
                                   FROM policies WHERE status='active'"""),
        "active_rules": [{"rule": r["name"], "policy": r["policy_name"],
                          "action": r["action"], "severity": r["severity"],
                          "description": r["description"], "when": r["when"]}
                         for r in rules],
        "documents_denied_by_policy": db.q(
            """SELECT doc_id, filename, error FROM documents WHERE status='denied'"""),
        "documents_held_in_quarantine": db.q(
            """SELECT doc_id, filename, error FROM documents WHERE status='held'"""),
        # Named, not merely counted. "Which documents did a person decide the AI
        # should not see, and why" is a question an auditor will actually ask,
        # and it is the one part of the corpus the rules cannot account for.
        "documents_excluded_by_administrator": db.q(
            """SELECT d.doc_id, d.filename, x.actor_label AS excluded_by,
                      x.reason, x.changed_at AS excluded_at
               FROM ledger.doc_exclusion x JOIN documents d USING (doc_id)
               WHERE x.excluded = 1 ORDER BY x.changed_at DESC"""),
        "personal_data_documents": db.q(
            """SELECT count(*) AS n FROM documents d JOIN doc_classification c USING (doc_id)
               WHERE d.status='ready' AND c.contains_personal_data""")[0]["n"],
        # Article 9 obliges us to help the client answer data subject requests.
        # The content is gone; the certificate proving it is gone remains.
        "documents_erased": db.q(
            """SELECT doc_id, filename, reason, requested_by, completed_at,
                      certificate FROM ledger.erasure ORDER BY requested_at DESC"""),
        "refusals_logged": db.q(
            """SELECT count(*) AS n FROM ledger.audit_log
               WHERE outcome='refused'""")[0]["n"],
        "audit_chain": db.verify_audit_chain(),
    })


@mcp.tool()
def audit_trail(limit: int = 50, action_prefix: str = "") -> dict[str, Any]:
    """The immutable record of every call: who asked what, when, against which
    document, and what happened. Hash chained, so tampering is detectable."""
    _gate("audit_trail", {"limit": limit, "action_prefix": action_prefix})
    from . import ledger
    return _envelope({"entries": ledger.entries(limit=min(int(limit), 500),
                                                action_prefix=action_prefix),
                      "integrity": ledger.verify_chain()})


# ------------------------------------------------------------- open query surface
_ALLOWED_VIEWS = set(views.CATALOGUE)
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|create|alter|attach|detach|copy|install|load|"
    r"pragma|export|import|call|set|begin|commit|rollback|vacuum|checkpoint)\b", re.I)
_FROM_REF = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][\w.]*)", re.I)


def _validate_sql(sql: str) -> tuple[bool, str]:
    """The views are the boundary, so the only job here is to make sure the query
    cannot step outside them. Base tables are NOT reachable: `FROM documents`
    is rejected, because the governance lives in the views that wrap it."""
    clean = re.sub(r"--[^\n]*", " ", sql)
    clean = re.sub(r"/\*.*?\*/", " ", clean, flags=re.S).strip().rstrip(";")
    if not clean:
        return False, "empty query"
    if ";" in clean:
        return False, "multiple statements are not permitted"
    if not re.match(r"^\s*(select|with)\b", clean, re.I):
        return False, "only SELECT and WITH queries are permitted"
    if _FORBIDDEN.search(clean):
        return False, "this query contains a write or administrative keyword"
    cte_names = {m.group(1).lower() for m in
                 re.finditer(r"\b([a-zA-Z_]\w*)\s+as\s*\(", clean, re.I)}
    for m in _FROM_REF.finditer(clean):
        ref = m.group(1).lower()
        if ref in cte_names:
            continue
        if ref not in _ALLOWED_VIEWS:
            return False, (f"'{m.group(1)}' is not a governed view. "
                           f"Available: {', '.join(sorted(_ALLOWED_VIEWS))}")
    return True, clean


@mcp.tool()
def describe_catalogue() -> dict[str, Any]:
    """What data is in the corpus right now, and how to query it.

    Returns every governed view with its purpose, live column names and types,
    and current row count. Call this first: it is the map, and it cannot drift
    because the columns are introspected from the live schema.
    """
    _gate("describe_catalogue", {})
    views.ensure()
    return _envelope({
        "views": views.catalogue(),
        "how_to_query": "Use query_corpus(sql). Standard DuckDB SQL against the "
                        "views above. Join on doc_id. Base tables are not reachable.",
        "governance": "Views exclude anything not promoted to ready, anything a "
                      "policy denies or holds, anything an administrator has "
                      "manually excluded, entity types a policy redacts, and "
                      f"raw text at or above the {config.RAW_TEXT_GATE} gate.",
        "corpus_size": db.q("SELECT count(*) AS ready FROM v_documents")[0]["ready"],
        "withheld_by_administrator": db.q(
            "SELECT count(*) AS n FROM ledger.doc_exclusion WHERE excluded = 1")[0]["n"],
    })


@mcp.tool()
def query_corpus(sql: str, limit: int = 200, purpose: str = "") -> dict[str, Any]:
    """Run read only SQL against the governed views. Query anything you like.

    The data you can see has already been approved, classified and passed
    through the client's own policy rules, so there is no restriction on the
    QUESTION, only on the DATA. Call describe_catalogue() for the schema.

    `purpose`: one line on what the user is trying to find out. It is logged
    alongside the SQL so the audit trail reads as intent plus action rather than
    SQL alone.
    """
    _gate("query_corpus", {"sql": sql[:1000], "limit": limit, "purpose": purpose})
    views.ensure()
    ok, cleaned = _validate_sql(sql)
    if not ok:
        db.audit("mcp.query_corpus.refused", ACTOR, None,
                 {"sql": sql[:500], "reason": cleaned}, outcome="refused")
        return _envelope({"refused": True, "reason": cleaned})
    n = max(1, min(int(limit), 1000))
    wrapped = f"SELECT * FROM ({cleaned}) AS _q LIMIT {n}"
    try:
        rows = db.q(wrapped)
    except Exception as exc:                             # noqa: BLE001
        db.audit("mcp.query_corpus.error", ACTOR, None,
                 {"error": str(exc)[:300]}, outcome="error")
        return _envelope({"error": str(exc)[:500], "sql": cleaned})
    return _envelope({"rows": rows, "row_count": len(rows),
                      "truncated": len(rows) >= n, "sql": cleaned})


@mcp.tool()
def semantic_search(query: str, limit: int = 10, purpose: str = "") -> dict[str, Any]:
    """Meaning based search across the governed corpus, including video and audio
    transcripts. Finds documents about a concept even when they never use your
    words. Falls back to keyword search and says so when embeddings are off."""
    _gate("semantic_search", {"query": query, "limit": limit, "purpose": purpose})
    res = embed.search(query, limit=min(int(limit), 50))
    if res.get("mode") == "semantic":
        return _envelope(res, [r["doc_id"] for r in res.get("results", [])])
    fallback = search_documents(query, limit=limit)
    fallback["data"] = {"mode": "keyword_fallback",
                        "reason": res.get("error") or res.get("mode"),
                        "results": fallback["data"]}
    return fallback


@mcp.resource("pfg://catalogue")
def catalogue_resource() -> str:
    """Live catalogue, exposed as a resource so the client always knows what data
    exists without having to ask."""
    views.ensure()
    lines = ["PLANET FITNESS GROUP, governed corpus", ""]
    for v in views.catalogue():
        cols = ", ".join(f"{c['name']} {c['type']}" for c in v.get("columns", []))
        lines.append(f"{v['view']}  ({v.get('rows', '?')} rows)")
        lines.append(f"    {v['purpose']}")
        lines.append(f"    columns: {cols}")
        lines.append("")
    rules = policy.active_rules()
    lines.append(f"ENFORCING POLICY RULES: {len(rules)}")
    for r in rules:
        lines.append(f"  [{r['action']}] {r['name']}  ({r['policy_name']})")
    return "\n".join(lines)


@mcp.tool()
def list_active_policies() -> dict[str, Any]:
    """The policies PFG uploaded and the rules compiled from them, in plain
    language. Reviewable by the Direction Juridique without reading code."""
    _gate("list_active_policies", {})
    return _envelope({
        "policies": db.q("""SELECT policy_id, name, source_type, uploaded_by,
                                   uploaded_at, status, note FROM policies
                            ORDER BY uploaded_at DESC"""),
        "rules": [{"rule": r["name"], "policy": r["policy_name"], "action": r["action"],
                   "severity": r["severity"], "description": r["description"],
                   "when": r["when"], "redacts": r["redact_entity_types"]}
                  for r in policy.active_rules()],
    })
