"""Governed views: the boundary between "query anything" and "query anything you
are allowed to".

The user's rule is that once data is uploaded and approved, Claude can query
anything. That is right, and it does not weaken the control, because the control
moves from WHICH QUESTIONS may be asked to WHICH DATA is visible.

So Claude gets real SQL, but only ever against these views. Each one has the
governance already baked in:

  * only documents the pipeline promoted to `ready`
  * only documents whose compiled policy decision permits the surface
  * only documents an administrator has not manually excluded
  * entity types a policy redacts are removed at the view, not at the caller
  * raw text is excluded for anything at or above the sensitivity gate

`doc_access` is the materialised policy decision per document. It is refreshed
when a document is ingested and whenever a rule is switched on or off, so the
views always reflect the rules that are enforcing right now.

## Manual exclusion is a ONE WAY override

Rules generalise; judgement does not. An administrator will always know things
about a specific file that no rule expresses: it is a draft, it is superseded, it
was shared in confidence, it is simply not something they want an AI answering
from. `doc_exclusions` is that intervention, and it is deliberately asymmetric:

  * **Excluding always wins.** It overrides the policy engine, so a person can
    always be more restrictive than the rules.
  * **Including grants nothing.** It only clears a manual exclusion. It cannot
    resurrect a document the policy denied, held or never promoted.

That asymmetry is the whole point. If "include" could override policy it would be
a hole in the control rather than an addition to it, and every rule in the system
would become advisory. A human may always subtract; only the policy may add.

`doc_exclusions` is deliberately NOT part of `doc_access`: `refresh_access()`
rebuilds that table from the rules, and a human decision must not be erasable by
a rule being toggled.
"""
from __future__ import annotations

from typing import Any

from . import config, db

ACCESS_SQL = """
CREATE TABLE IF NOT EXISTS doc_access (
    doc_id        VARCHAR PRIMARY KEY,
    action        VARCHAR,
    rule_name     VARCHAR,
    policy_name   VARCHAR,
    redact_types  VARCHAR,
    allow_raw     BOOLEAN,
    refreshed_at  TIMESTAMP
);
"""

VIEWS_SQL = {
    "v_documents": """
        CREATE OR REPLACE VIEW v_documents AS
        SELECT d.doc_id, d.filename, d.modality, d.brand, d.extension,
               d.size_bytes, d.sha256, d.uploaded_by, d.uploaded_at, d.processed_at,
               c.sensitivity, c.business_category, c.contains_personal_data,
               c.personal_data_types, c.language, c.summary,
               c.model AS classified_by,
               a.action AS policy_action, a.rule_name AS policy_rule
        FROM documents d
        LEFT JOIN doc_classification c USING (doc_id)
        LEFT JOIN doc_access a USING (doc_id)
        LEFT JOIN doc_exclusions x USING (doc_id)
        WHERE d.status = 'ready'
          AND NOT coalesce(x.excluded, FALSE)
          AND coalesce(a.action,'allow') NOT IN ('deny_ingest','hold_quarantine')
    """,
    "v_content": """
        CREATE OR REPLACE VIEW v_content AS
        SELECT ch.doc_id, d.filename, d.modality, d.brand,
               c.sensitivity, c.business_category,
               ch.seq, ch.n_chars, ch.text
        FROM doc_chunks ch
        JOIN documents d USING (doc_id)
        LEFT JOIN doc_classification c USING (doc_id)
        LEFT JOIN doc_access a USING (doc_id)
        LEFT JOIN doc_exclusions x USING (doc_id)
        WHERE d.status = 'ready'
          AND NOT coalesce(x.excluded, FALSE)
          AND coalesce(a.allow_raw, TRUE)
          AND coalesce(a.action,'allow') NOT IN
              ('deny_ingest','hold_quarantine','deny_raw_text')
    """,
    "v_entities": """
        CREATE OR REPLACE VIEW v_entities AS
        SELECT e.doc_id, d.filename, d.brand, d.modality,
               c.sensitivity, e.entity_type, e.entity_value, e.mentions
        FROM doc_entities e
        JOIN documents d USING (doc_id)
        LEFT JOIN doc_classification c USING (doc_id)
        LEFT JOIN doc_access a USING (doc_id)
        LEFT JOIN doc_exclusions x USING (doc_id)
        WHERE d.status = 'ready'
          AND NOT coalesce(x.excluded, FALSE)
          AND coalesce(a.action,'allow') NOT IN ('deny_ingest','hold_quarantine')
          AND NOT contains(lower(coalesce(a.redact_types,'')), lower(e.entity_type))
    """,
    "v_technical": """
        CREATE OR REPLACE VIEW v_technical AS
        SELECT t.doc_id, d.filename, d.modality, t.key, t.value
        FROM doc_technical t
        JOIN documents d USING (doc_id)
        LEFT JOIN doc_access a USING (doc_id)
        LEFT JOIN doc_exclusions x USING (doc_id)
        WHERE d.status = 'ready'
          AND NOT coalesce(x.excluded, FALSE)
          AND coalesce(a.action,'allow') NOT IN ('deny_ingest','hold_quarantine')
    """,
    # The compliance view KEEPS excluded documents and names them. An auditor's
    # question is "what was withheld from the AI, and on whose authority" -- a
    # view that hid its own exclusions could not answer it.
    "v_governance": """
        CREATE OR REPLACE VIEW v_governance AS
        SELECT d.doc_id, d.filename, d.status, d.error,
               c.sensitivity, c.contains_personal_data, c.business_category,
               a.action AS policy_action, a.rule_name, a.policy_name, a.redact_types,
               coalesce(x.excluded, FALSE) AS manually_excluded,
               x.actor  AS excluded_by,
               x.reason AS exclusion_reason,
               x.changed_at AS excluded_at
        FROM documents d
        LEFT JOIN doc_classification c USING (doc_id)
        LEFT JOIN doc_access a USING (doc_id)
        LEFT JOIN doc_exclusions x USING (doc_id)
    """,
    "v_audit": """
        CREATE OR REPLACE VIEW v_audit AS
        SELECT seq, ts, actor, action, doc_id, outcome, detail FROM audit_log
    """,
}

# What each view answers, in business language. Served to Claude as a resource so
# the catalogue is always in context rather than needing a tool call to discover.
CATALOGUE = {
    "v_documents": "One row per governed document: filename, modality, brand, "
                   "sensitivity, business category, summary, whether it holds personal data.",
    "v_content": "Extracted text in chunks, for documents whose sensitivity and policy "
                 "permit raw text. Join to v_documents on doc_id.",
    "v_entities": "Named entities per document (person, organisation, club, programme, "
                  "money, date). Types a policy redacts are absent from this view entirely.",
    "v_technical": "Deterministic technical metadata: pages, slides, duration, codec, "
                   "dimensions, EXIF, author.",
    "v_governance": "Every document including denied, held and manually excluded ones, "
                    "with the policy decision that applied and, where an administrator "
                    "excluded a document by hand, who did it and why. Use this to "
                    "answer compliance questions.",
    "v_audit": "The hash chained audit log. Every call made against this corpus.",
}


def ensure() -> None:
    db.execute(ACCESS_SQL.strip())
    for sql in VIEWS_SQL.values():
        db.execute(sql)


def refresh_access(doc_id: str | None = None) -> int:
    """Materialise the current policy decision per document.

    Called after ingestion and after any rule is switched on or off, so the views
    always reflect the rules enforcing right now rather than at upload time.
    """
    from . import policy
    ensure()
    ids = ([doc_id] if doc_id else
           [r["doc_id"] for r in db.q("SELECT doc_id FROM documents")])
    gate = config.SENSITIVITY_ORDER.index(config.RAW_TEXT_GATE)
    for did in ids:
        facts = policy.facts_for_doc(did)
        if not facts:
            continue
        d = policy.evaluate(facts)
        try:
            rank = config.SENSITIVITY_ORDER.index(facts.get("sensitivity", "confidential"))
        except ValueError:
            rank = len(config.SENSITIVITY_ORDER)
        allow_raw = (rank < gate) and d["action"] not in (
            "deny_raw_text", "deny_ingest", "hold_quarantine")
        db.execute("DELETE FROM doc_access WHERE doc_id = ?", [did])
        db.execute("INSERT INTO doc_access VALUES (?,?,?,?,?,?,now())",
                   [did, d["action"], d.get("rule"), d.get("policy"),
                    ", ".join(d.get("redact_entity_types") or []), allow_raw])
    return len(ids)


# ---------------------------------------------------------------- manual exclusion
# The views above are not the only path to data: several MCP tools read the base
# tables directly because they need columns the views do not carry. Every one of
# them appends this fragment, so there is ONE definition of "excluded" and no tool
# can quietly forget it. `d` is the `documents` alias in each of those queries.
NOT_EXCLUDED = ("d.doc_id NOT IN "
                "(SELECT doc_id FROM doc_exclusions WHERE excluded)")


def set_excluded(doc_id: str, excluded: bool, actor: str = "admin",
                 reason: str = "") -> dict[str, Any]:
    """Exclude a single document from everything Claude can reach, or put it back.

    Excluding is absolute and takes effect on the next call: it is a WHERE clause
    in the views and in every tool that reads a base table, not a filter applied
    after retrieval. Including only removes the exclusion; the policy engine still
    has the final say on whether the document is reachable at all.
    """
    ensure()
    rows = db.q("SELECT filename, status FROM documents WHERE doc_id = ?", [doc_id])
    if not rows:
        raise KeyError(doc_id)
    doc = rows[0]

    db.execute("DELETE FROM doc_exclusions WHERE doc_id = ?", [doc_id])
    if excluded:
        db.execute("INSERT INTO doc_exclusions VALUES (?,?,?,?,now())",
                   [doc_id, True, (reason or "")[:500], actor])

    # A decision about what an AI may see is itself evidence. Both directions are
    # logged, so "who put this back, and when" is answerable as well.
    db.audit("document.excluded" if excluded else "document.included",
             actor, doc_id,
             {"filename": doc["filename"], "status": doc["status"],
              "reason": reason or None},
             outcome="excluded" if excluded else "included")

    return {"doc_id": doc_id, "filename": doc["filename"], "excluded": excluded,
            "reason": reason or None, "actor": actor,
            "queryable": (not excluded) and doc["status"] == "ready"}


def exclusion(doc_id: str) -> dict[str, Any] | None:
    """The exclusion record for one document, or None if it is not excluded."""
    ensure()
    rows = db.q("SELECT * FROM doc_exclusions WHERE doc_id = ? AND excluded", [doc_id])
    return rows[0] if rows else None


def excluded_map() -> dict[str, dict[str, Any]]:
    """Every current exclusion, keyed by doc_id, for list rendering."""
    ensure()
    return {r["doc_id"]: r
            for r in db.q("SELECT * FROM doc_exclusions WHERE excluded")}


def catalogue() -> list[dict[str, Any]]:
    """The map, as data. Columns are introspected live so they cannot drift."""
    ensure()
    out = []
    for name, purpose in CATALOGUE.items():
        try:
            cols = db.q(f"PRAGMA table_info('{name}')")
            n = db.q(f"SELECT count(*) AS n FROM {name}")[0]["n"]
        except Exception as exc:                         # noqa: BLE001
            out.append({"view": name, "purpose": purpose, "error": str(exc)[:200]})
            continue
        out.append({
            "view": name, "purpose": purpose, "rows": n,
            "columns": [{"name": c["name"], "type": c["type"]} for c in cols],
        })
    return out
