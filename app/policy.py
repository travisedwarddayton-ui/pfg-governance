"""Policy as data.

An administrator uploads the organisation's own policy (a Charte IA, a GDPR
note, a Qualiopi requirement, a one line rule typed into the box). A LangGraph
flow compiles that natural language into a CONSTRAINED rule schema, and a
deterministic engine enforces the compiled rules.

The important architectural property:

    the model WRITES the rule, the engine ENFORCES it.

No model sits in the enforcement path. A rule is a small auditable record, not
generated code, so the Direction Juridique can read the whole rule set in plain
language and a regulator can be shown exactly what was enforced and when.

    upload ─▶ extract ─▶ compile ─▶ validate ─┬─▶ activate ─▶ END
                                              └─▶ reject  ─▶ END
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import config, db, extractors, llm, vocabulary

ACTIONS = ["deny_ingest", "hold_quarantine", "require_review",
           "deny_raw_text", "redact_entities", "allow"]

# Ordered strongest first. The strongest matching action wins.
PRECEDENCE = {a: i for i, a in enumerate(ACTIONS)}

RULE_SCHEMA = {
    "type": "object",
    "properties": {
        "rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "when": {
                        "type": "object",
                        "properties": {
                            "sensitivity_in": {"type": "array", "items": {"type": "string"}},
                            "contains_personal_data": {"type": "boolean"},
                            "personal_data_types_any": {"type": "array", "items": {"type": "string"}},
                            "business_category_in": {"type": "array", "items": {"type": "string"}},
                            "modality_in": {"type": "array", "items": {"type": "string"}},
                            "brand_in": {"type": "array",
                                         "items": {"type": "string", "enum": config.BRANDS}},
                            "entity_types_any": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "action": {"type": "string", "enum": ACTIONS},
                    "redact_entity_types": {"type": "array", "items": {"type": "string"}},
                    "severity": {"type": "string", "enum": ["block", "warn"]},
                },
                "required": ["name", "description", "when", "action", "severity"],
            },
        }
    },
    "required": ["rules"],
}

COMPILE_SYSTEM = f"""You compile an organisation's written policy into enforceable rules
for a data governance system at Planet Fitness Group.

You may ONLY use these actions:
  deny_ingest      refuse the file entirely, it is deleted and never stored
  hold_quarantine  accept but never make queryable, held for review
  require_review   make queryable but flag for human review
  deny_raw_text    queryable as metadata and summary, raw text never returned
  redact_entities  strip the named entity types from any answer
  allow            explicitly permit

Conditions available in `when` (omit any you do not need, all present ones must match):
  sensitivity_in           any of: {", ".join(config.SENSITIVITY_ORDER)}
  contains_personal_data   true or false
  personal_data_types_any  MUST be from this fixed list ONLY:
                           {", ".join(config.PERSONAL_DATA_TYPES)}
                           Use `health` for any PHI, medical or clinical data.
  business_category_in     MUST be from this fixed list ONLY:
                           {", ".join(vocabulary.CATEGORIES)}
  modality_in              text, document, presentation, spreadsheet, image, video, audio, other
  brand_in                 MUST be from this fixed list ONLY:
                           {", ".join(config.BRANDS)}
                           Use this when a policy applies to one brand or entity
                           rather than to the group. Annexe 3 of the engagement
                           requires cloisonnement, partition between entities,
                           and this is the condition that expresses it.
  entity_types_any         MUST be from this fixed list ONLY:
                           {", ".join(vocabulary.ENTITY_TYPES)}

Rules:
- Produce the SMALLEST set of rules that expresses the policy. Do not invent policy.
- If the policy forbids a category of data outright, use deny_ingest with severity block.
- If the policy restricts use rather than possession, prefer deny_raw_text or redact_entities.
- Every rule needs a short name and a description quoting or closely paraphrasing the
  source policy, so a reader can trace the rule back to the text.
Answer only with JSON matching the schema."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS policies (
    policy_id    VARCHAR PRIMARY KEY,
    name         VARCHAR,
    source_type  VARCHAR,
    source_text  VARCHAR,
    uploaded_by  VARCHAR,
    uploaded_at  TIMESTAMP,
    status       VARCHAR,
    note         VARCHAR
);

CREATE TABLE IF NOT EXISTS policy_rules (
    rule_id             VARCHAR PRIMARY KEY,
    policy_id           VARCHAR,
    name                VARCHAR,
    description         VARCHAR,
    when_json           VARCHAR,
    action              VARCHAR,
    redact_entity_types VARCHAR,
    severity            VARCHAR,
    active              BOOLEAN,
    created_at          TIMESTAMP
);
"""


def ensure_schema() -> None:
    for stmt in SCHEMA_SQL.strip().split(";\n\n"):
        if stmt.strip():
            db.execute(stmt)


# ------------------------------------------------------------ compilation graph
class PolicyState(TypedDict, total=False):
    policy_id: str
    name: str
    source_type: str
    tmp_path: str
    filename: str
    raw_text: str
    uploaded_by: str
    rules: list[dict[str, Any]]
    status: str
    note: str


def n_extract(state: PolicyState) -> PolicyState:
    if state.get("raw_text"):
        return {"raw_text": state["raw_text"][:60000]}
    modality = extractors.modality_for(state.get("filename", "policy.txt"))
    text, _ = extractors.extract(state["tmp_path"], state["filename"], modality)
    return {"raw_text": (text or "")[:60000]}


def n_compile(state: PolicyState) -> PolicyState:
    text = (state.get("raw_text") or "").strip()
    if not text:
        return {"rules": [], "status": "rejected", "note": "no readable text in policy"}
    if not llm.available():
        return {"rules": [], "status": "rejected",
                "note": "local model unavailable, cannot compile policy"}
    try:
        out = llm.json_call(COMPILE_SYSTEM, f"POLICY TEXT:\n\n{text}",
                            RULE_SCHEMA, max_tokens=2500,
                            model=config.LLM_MODEL_POLICY)
        return {"rules": out.get("rules") or []}
    except Exception as exc:                             # noqa: BLE001
        return {"rules": [], "status": "rejected",
                "note": f"compile failed: {type(exc).__name__}: {exc}"[:400]}


def n_validate(state: PolicyState) -> PolicyState:
    """Drop anything the engine cannot actually enforce. Unenforceable rules are
    worse than no rules, because they read as protection."""
    good, dropped = [], []
    for r in state.get("rules") or []:
        if not isinstance(r, dict):
            continue
        if r.get("action") not in ACTIONS:
            dropped.append(f"{r.get('name', '?')}: unknown action {r.get('action')}")
            continue
        when = r.get("when") or {}
        # KNOWN_CONDITIONS, not a second hardcoded list. This tuple was written
        # out by hand and did not gain `brand_in` when the matcher did, so a
        # partition rule compiled correctly and was then dropped here as having
        # no enforceable condition. One list, one place, or they drift apart.
        if not isinstance(when, dict):
            dropped.append(f"{r.get('name', '?')}: no enforceable condition")
            continue
        # Checked BEFORE the emptiness test, because a typo produces both symptoms
        # and only one of the two messages tells the administrator what to fix.
        # "unknown condition sensitivty_in" names the problem; "no enforceable
        # condition" sends them looking for a rule they already wrote.
        alien = sorted(set(when) - KNOWN_CONDITIONS)
        if alien:
            dropped.append(f"{r.get('name','?')}: unknown condition(s) {', '.join(alien)}")
            continue
        if not any(when.get(k) not in (None, [], "") for k in KNOWN_CONDITIONS):
            dropped.append(f"{r.get('name', '?')}: no enforceable condition")
            continue
        if when.get("brand_in"):
            brands = [b for b in when["brand_in"]
                      if str(b).strip().lower() in {x.lower() for x in config.BRANDS}]
            if not brands:
                dropped.append(f"{r.get('name','?')}: brand_in names no known brand")
                continue
            when["brand_in"] = brands
            r["when"] = when
        if when.get("personal_data_types_any"):
            allowed = [t for t in when["personal_data_types_any"]
                       if t in config.PERSONAL_DATA_TYPES]
            if not allowed:
                dropped.append(f"{r.get('name','?')}: personal_data_types not in vocabulary")
                continue
            when["personal_data_types_any"] = allowed
            r["when"] = when
        if r.get("severity") not in ("block", "warn"):
            r["severity"] = "block"
        good.append(r)
    note = f"{len(good)} enforceable"
    if dropped:
        note += f", {len(dropped)} dropped: " + "; ".join(dropped[:4])
    return {"rules": good, "note": note,
            "status": "active" if good else "rejected"}


def route_validate(state: PolicyState) -> str:
    return "activate" if state.get("status") == "active" else "reject"


def n_activate(state: PolicyState) -> PolicyState:
    pid = state["policy_id"]
    db.execute("""INSERT INTO policies VALUES (?,?,?,?,?,?,?,?)""",
               [pid, state.get("name", "policy"), state.get("source_type", "upload"),
                (state.get("raw_text") or "")[:20000], state.get("uploaded_by", "admin"),
                _utcnow(), "active", state.get("note", "")])
    for r in state.get("rules") or []:
        db.execute("INSERT INTO policy_rules VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [uuid.uuid4().hex, pid, r.get("name", "rule")[:200],
                    r.get("description", "")[:1000],
                    json.dumps(r.get("when") or {}, ensure_ascii=False),
                    r["action"],
                    ", ".join(r.get("redact_entity_types") or [])[:300],
                    r.get("severity", "block"), False, _utcnow()])
    db.audit("policy.compiled", state.get("uploaded_by", "admin"), None,
             {"policy_id": pid, "name": state.get("name"),
              "rules_proposed": [r.get("name") for r in state.get("rules") or []],
              "enforcing": False,
              "note": "rules staged PENDING, no enforcement until confirmed"})
    return {"status": "active"}


def n_reject(state: PolicyState) -> PolicyState:
    pid = state["policy_id"]
    db.execute("""INSERT INTO policies VALUES (?,?,?,?,?,?,?,?)""",
               [pid, state.get("name", "policy"), state.get("source_type", "upload"),
                (state.get("raw_text") or "")[:20000], state.get("uploaded_by", "admin"),
                _utcnow(), "rejected", state.get("note", "")])
    db.audit("policy.reject", state.get("uploaded_by", "admin"), None,
             {"policy_id": pid, "note": state.get("note")}, outcome="rejected")
    return {"status": "rejected"}


def build_policy_graph():
    g = StateGraph(PolicyState)
    g.add_node("extract", n_extract)
    g.add_node("compile", n_compile)
    g.add_node("validate", n_validate)
    g.add_node("activate", n_activate)
    g.add_node("reject", n_reject)
    g.add_edge(START, "extract")
    g.add_edge("extract", "compile")
    g.add_edge("compile", "validate")
    g.add_conditional_edges("validate", route_validate,
                            {"activate": "activate", "reject": "reject"})
    g.add_edge("activate", END)
    g.add_edge("reject", END)
    return g.compile()


POLICY_GRAPH = build_policy_graph()


def compile_policy(name: str, uploaded_by: str = "admin", tmp_path: str | None = None,
                   filename: str | None = None, raw_text: str | None = None) -> dict[str, Any]:
    ensure_schema()
    pid = uuid.uuid4().hex
    state: PolicyState = {"policy_id": pid, "name": name, "uploaded_by": uploaded_by,
                          "source_type": "text" if raw_text else "file"}
    if raw_text:
        state["raw_text"] = raw_text
    else:
        state["tmp_path"] = tmp_path or ""
        state["filename"] = filename or "policy.txt"
    final = POLICY_GRAPH.invoke(state)
    return {"policy_id": pid, "status": final.get("status"),
            "note": final.get("note"), "rules": final.get("rules") or []}


# ------------------------------------------------------------ enforcement engine
def active_rules() -> list[dict[str, Any]]:
    ensure_schema()
    rows = db.q("""SELECT r.*, p.name AS policy_name FROM policy_rules r
                   JOIN policies p ON p.policy_id = r.policy_id
                   WHERE r.active AND p.status = 'active'
                   ORDER BY r.created_at""")
    for r in rows:
        try:
            r["when"] = json.loads(r["when_json"])
        except Exception:                                # noqa: BLE001
            r["when"] = {}
    return rows


# The conditions this matcher understands. Anything else is a rule the engine
# cannot enforce, and it must not be treated as a rule that passes.
KNOWN_CONDITIONS = {
    "sensitivity_in", "contains_personal_data", "personal_data_types_any",
    "business_category_in", "modality_in", "entity_types_any", "brand_in",
}


def _matches(when: dict[str, Any], facts: dict[str, Any]) -> bool:
    def norm(xs):
        return {str(x).strip().lower() for x in (xs or []) if str(x).strip()}

    # A condition the matcher does not understand is not a match and not a miss.
    #
    # Found by falsifying the brand partition test against the previous code: the
    # matcher checked the keys it knew and ignored the rest, so a rule carrying
    # `brand_in` matched every document. The restriction was not merely absent,
    # it read as satisfied. The same held for any typo.
    #
    # Resolving it either way is wrong and both ways are silent. Ignoring the
    # condition makes a deny rule over-block and an allow rule over-permit.
    # Treating it as a miss makes a deny rule under-block, which is worse.
    # `unenforceable` is neither: evaluate() turns it into a hold with the rule
    # named, so a person decides. See _unenforceable below.
    if set(when) - KNOWN_CONDITIONS:
        return "unenforceable"

    if when.get("sensitivity_in"):
        if str(facts.get("sensitivity", "")).lower() not in norm(when["sensitivity_in"]):
            return False
    if when.get("contains_personal_data") is not None:
        if bool(facts.get("contains_personal_data")) != bool(when["contains_personal_data"]):
            return False
    if when.get("personal_data_types_any"):
        have = norm(facts.get("personal_data_types"))
        want = norm(when["personal_data_types_any"])
        # substring match either direction: "health data" should match "health"
        if not any(w in h or h in w for h in have for w in want):
            return False
    if when.get("business_category_in"):
        if str(facts.get("business_category", "")).lower() not in norm(when["business_category_in"]):
            return False
    if when.get("modality_in"):
        if str(facts.get("modality", "")).lower() not in norm(when["modality_in"]):
            return False
    # Partition. facts_for_doc has always returned the brand; there was simply no
    # condition that could read it, so a rule could not be scoped to one entity.
    if when.get("brand_in"):
        if str(facts.get("brand", "")).lower() not in norm(when["brand_in"]):
            return False
    if when.get("entity_types_any"):
        if not (norm(facts.get("entity_types")) & norm(when["entity_types_any"])):
            return False
    return True


def unenforceable(when: dict[str, Any]) -> set[str]:
    """The conditions in this rule that the engine cannot evaluate."""
    return set(when) - KNOWN_CONDITIONS


def evaluate(facts: dict[str, Any]) -> dict[str, Any]:
    """Deterministic. Returns the effective decision plus every rule that fired.

    Three outcomes, not two. A rule either matches, misses, or cannot be
    evaluated at all, and the third is resolved by a person rather than by a
    default. Holding is the only honest response to "there is a rule here and I
    do not know what it means".
    """
    rules = active_rules()
    broken = [r for r in rules if unenforceable(r["when"])]
    if broken:
        names = ", ".join(sorted(r["name"] for r in broken))
        conds = sorted({c for r in broken for c in unenforceable(r["when"])})
        return {
            "action": "hold_quarantine", "severity": "block",
            "rule": broken[0]["name"], "policy": broken[0]["policy_name"],
            "redact_entity_types": [],
            "unenforceable": conds,
            "reason": f"held because {len(broken)} active rule(s) use conditions this "
                      f"engine cannot evaluate ({', '.join(conds)}): {names}. "
                      f"Fix or deactivate the rule; nothing is decided by default.",
            "fired": [{"rule": r["name"], "policy": r["policy_name"],
                       "action": r["action"], "severity": r["severity"]} for r in broken],
        }
    fired = [r for r in rules if _matches(r["when"], facts) is True]
    if not fired:
        return {"action": "allow", "severity": "warn", "fired": [],
                "redact_entity_types": []}
    blocking = [r for r in fired if r["severity"] == "block"] or fired
    strongest = min(blocking, key=lambda r: PRECEDENCE.get(r["action"], 99))
    redact: set[str] = set()
    for r in fired:
        if r["action"] == "redact_entities":
            redact |= {t.strip().lower() for t in (r["redact_entity_types"] or "").split(",") if t.strip()}
    return {
        "action": strongest["action"],
        "severity": strongest["severity"],
        "rule": strongest["name"],
        "policy": strongest["policy_name"],
        "redact_entity_types": sorted(redact),
        "fired": [{"rule": r["name"], "policy": r["policy_name"],
                   "action": r["action"], "severity": r["severity"]} for r in fired],
    }


def facts_for_doc(doc_id: str) -> dict[str, Any]:
    rows = db.q("""SELECT d.modality, d.brand, d.filename,
                          c.sensitivity, c.contains_personal_data,
                          c.personal_data_types, c.business_category
                   FROM documents d LEFT JOIN doc_classification c USING (doc_id)
                   WHERE d.doc_id = ?""", [doc_id])
    if not rows:
        return {}
    r = rows[0]
    ents = db.q("SELECT DISTINCT entity_type FROM doc_entities WHERE doc_id = ?", [doc_id])
    return {"modality": r["modality"], "brand": r["brand"], "filename": r["filename"],
            "sensitivity": r["sensitivity"] or "confidential",
            "contains_personal_data": bool(r["contains_personal_data"]),
            "personal_data_types": [t.strip() for t in (r["personal_data_types"] or "").split(",") if t.strip()],
            "business_category": r["business_category"] or "unclassified",
            "entity_types": [e["entity_type"] for e in ents]}


# ------------------------------------------------------ human oversight of rules
def all_rules() -> list[dict[str, Any]]:
    """Every compiled rule, active or pending, for the review page.

    A rule is compiled by a model but does NOT enforce until a human confirms it.
    That is the oversight step: AI Act Article 14 expressed as a toggle rather
    than as a paragraph in a manual.
    """
    ensure_schema()
    rows = db.q("""SELECT r.*, p.name AS policy_name, p.status AS policy_status
                   FROM policy_rules r JOIN policies p ON p.policy_id = r.policy_id
                   ORDER BY p.uploaded_at DESC, r.created_at""")
    for r in rows:
        try:
            r["when"] = json.loads(r["when_json"])
        except Exception:                                # noqa: BLE001
            r["when"] = {}
        r["enforcing"] = bool(r["active"]) and r["policy_status"] == "active"
    return rows


def set_rule_active(rule_id: str, active: bool, actor: str = "admin") -> dict[str, Any]:
    rows = db.q("SELECT name, action, severity FROM policy_rules WHERE rule_id = ?", [rule_id])
    if not rows:
        return {"ok": False, "error": "rule not found"}
    db.execute("UPDATE policy_rules SET active = ? WHERE rule_id = ?", [bool(active), rule_id])
    db.audit("policy.rule." + ("activate" if active else "deactivate"), actor, None,
             {"rule_id": rule_id, "rule": rows[0]["name"], "action": rows[0]["action"]})
    from . import views
    views.refresh_access()          # views must reflect the rules enforcing NOW
    return {"ok": True, "rule_id": rule_id, "active": bool(active), "rule": rows[0]["name"]}


def set_policy_rules_active(policy_id: str, active: bool, actor: str = "admin") -> dict[str, Any]:
    rows = db.q("SELECT rule_id FROM policy_rules WHERE policy_id = ?", [policy_id])
    for r in rows:
        set_rule_active(r["rule_id"], active, actor)
    return {"ok": True, "count": len(rows), "active": bool(active)}
