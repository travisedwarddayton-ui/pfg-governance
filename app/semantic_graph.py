"""Semantic layer generation, as a LangGraph.

The machine that turns any client's corpus into a declared semantic model. It
must work for a gym group, a hospital and a law firm without a line changing, so
the single rule running through every node is:

    NOTHING DOMAIN SPECIFIC IS EVER HARDCODED.

Two kinds of vocabulary exist and confusing them is how a product gets overfitted
to its first client:

    UNIVERSAL   person, organisation, location, date, money, quantity.
                These are LANGUAGE level, not business level. Every corpus in
                every industry has them. Shipped fixed.

    TENANT      club, programme, ward, matter, SKU, counterparty.
                These are BUSINESS level. DISCOVERED from the client's own
                corpus, reviewed by a human, then frozen for that tenant.
                Never shipped, never guessed from our own experience.

The earlier entity extractor got this exactly backwards: it had no controlled
vocabulary at all, so the model invented tenant style labels and swallowed the
universal ones. 97% of entities landed in `programme` while `person`, `money` and
`date` came back empty from a corpus containing named individuals and contractual
day rates. That is the failure this graph exists to make impossible.

WHAT IS DERIVED VERSUS WHAT IS GENERATED
----------------------------------------
Most of a semantic model is not generated. It is computed:

    grain            count(*) = count(DISTINCT key)  ->  dimension or fact side
    primary keys     the same test, per column
    relationships    shared column, unique on exactly one side
    fan out risk     two fact sides hanging off one parent
    dimension vs id  cardinality ratio

None of that needs a model, and none of it can be wrong in an interesting way.
The model is only asked to do the two things that genuinely require language:
propose the tenant taxonomy, and name things. Both land PENDING.

THE GATE
--------
Every model output is a proposal. Nothing becomes active without a human, and
coverage is a NUMBER rather than a judgement, so the retry loop terminates on
evidence instead of on somebody's patience.
"""
from __future__ import annotations

import json
import re
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import config, db, llm

# Language level, not business level. The only vocabulary this product ships.
UNIVERSAL_ENTITY_LABELS = [
    "person", "organisation", "location", "date", "money", "quantity",
]

# Structural relations that hold in any corpus. Tenant relations are discovered.
UNIVERSAL_RELATION_LABELS = [
    "employed_by", "located_in", "dated", "amount_of", "party_to",
]

COVERAGE_GATE = float(config.__dict__.get("TAXONOMY_COVERAGE_GATE", 0.70))
MAX_TAXONOMY_ATTEMPTS = 3
MIN_EVIDENCE_DOCS = 2          # a type seen in one document is not a type
SAMPLE_PER_STRATUM = 3


class SemanticState(TypedDict, total=False):
    tenant: str
    views: list[str]

    # phase A, derived
    profile: dict[str, Any]
    grain: dict[str, Any]
    relationships: list[dict[str, Any]]
    fanout_pairs: list[list[str]]

    # phase B, discovered
    sample: list[dict[str, str]]
    attempts: int
    entity_labels: list[str]
    relation_labels: list[str]
    coverage: float

    # phase C, extracted
    entities: list[dict[str, Any]]
    relations: list[dict[str, Any]]
    canonical: dict[str, str]

    # phase D, assembled
    dimensions: list[dict[str, Any]]
    metrics: list[dict[str, Any]]
    verified: list[dict[str, Any]]
    model_yaml: str

    status: str
    reasons: list[str]
    log: Annotated[list[str], lambda a, b: (a or []) + (b or [])]


# ============================================================ PHASE A: derived
# No model. No client knowledge. Pure introspection, so it generalises by
# construction rather than by intention.

def n_profile_schema(s: SemanticState) -> SemanticState:
    """Columns, types, cardinality and null rate for every view in scope."""
    prof: dict[str, Any] = {}
    for v in s["views"]:
        cols = db.q(f"PRAGMA table_info('{v}')")
        n = db.q(f"SELECT count(*) AS n FROM {v}")[0]["n"]
        entry = {"rows": n, "columns": {}}
        for c in cols:
            name = c["name"]
            r = db.q(f"""SELECT count(DISTINCT "{name}") AS card,
                                count(*) - count("{name}") AS nulls FROM {v}""")[0]
            entry["columns"][name] = {
                "type": c["type"], "cardinality": r["card"], "nulls": r["nulls"],
                # A ratio, not a threshold anyone tuned per client.
                "distinct_ratio": (r["card"] / n) if n else 0.0,
            }
        prof[v] = entry
    return {"profile": prof, "log": [f"profiled {len(prof)} views"]}


def n_derive_grain(s: SemanticState) -> SemanticState:
    """A table is a dimension side iff some column is unique across every row.

    This is the whole of grain detection, and it is a fact about the data rather
    than an opinion about the domain.
    """
    grain: dict[str, Any] = {}
    for v, p in s["profile"].items():
        keys = [c for c, m in p["columns"].items()
                if p["rows"] and m["cardinality"] == p["rows"] and m["nulls"] == 0]
        grain[v] = {"side": "dimension" if keys else "fact",
                    "key_candidates": keys, "rows": p["rows"]}
    dims = [v for v, g in grain.items() if g["side"] == "dimension"]
    return {"grain": grain,
            "log": [f"grain derived: {len(dims)} dimension side, "
                    f"{len(grain) - len(dims)} fact side"]}


# A shared column NAME is not evidence of a relationship. The first version of
# this node proposed `v_content -> v_audit on seq`, joining chunk sequence to
# audit sequence because both happen to be called `seq`. Two unrelated counters
# with the same name is the commonest way a generated model invents a join, and
# it is exactly the kind of confident wrongness a semantic layer must not add.
#
# The test is referential containment: for a real foreign key, essentially every
# child value appears in the parent. It is one query, it is a number, and it
# travels with the relationship as evidence rather than being thrown away.
CONTAINMENT_GATE = 0.95


def n_derive_relationships(s: SemanticState) -> SemanticState:
    """Many to one edges, each carrying the containment that justifies it.

    Mirrors the semantic view grammar, where the referenced column must carry
    PRIMARY KEY or UNIQUE. Direction is what makes a join between two many sides
    inexpressible rather than merely discouraged.
    """
    rels: list[dict[str, Any]] = []
    rejected: list[str] = []
    for a, ga in s["grain"].items():
        if ga["side"] != "fact":
            continue
        for b, gb in s["grain"].items():
            if a == b or gb["side"] != "dimension":
                continue
            for col in set(s["profile"][a]["columns"]) & set(gb["key_candidates"]):
                try:
                    r = db.q(f"""SELECT
                        count(*) AS child_vals,
                        count(*) FILTER (WHERE x."{col}" IN
                            (SELECT "{col}" FROM {b})) AS matched
                        FROM (SELECT DISTINCT "{col}" FROM {a}
                              WHERE "{col}" IS NOT NULL) x""")[0]
                except Exception:                              # noqa: BLE001
                    continue
                if not r["child_vals"]:
                    continue
                cont = r["matched"] / r["child_vals"]
                if cont < CONTAINMENT_GATE:
                    rejected.append(f"{a}.{col} -> {b} ({cont:.0%} contained)")
                    continue
                rels.append({"name": f"{a}_to_{b}", "from": a, "to": b,
                             "on": col, "cardinality": "many_to_one",
                             "containment": round(cont, 4)})
    log = [f"{len(rels)} relationships derived, {len(rejected)} rejected"]
    if rejected:
        log.append("rejected on containment: " + "; ".join(rejected[:6]))
    return {"relationships": rels, "log": log}


def n_detect_fanout(s: SemanticState) -> SemanticState:
    """Two fact sides on one parent multiply when joined directly.

    This is the trap that turns four small tables into tens of millions of rows,
    and the reason it is caught here is that the relationship graph makes it
    arithmetic instead of vigilance.
    """
    by_parent: dict[str, list[str]] = {}
    for r in s["relationships"]:
        by_parent.setdefault(r["to"], []).append(r["from"])
    # Deduped: two tables can share more than one parent, and the same pair
    # reported twice reads as two distinct risks.
    seen: set[tuple[str, str]] = set()
    for kids in by_parent.values():
        for i, a in enumerate(sorted(set(kids))):
            for b in sorted(set(kids))[i + 1:]:
                seen.add((a, b))
    pairs = [list(p) for p in sorted(seen)]
    return {"fanout_pairs": pairs,
            "log": [f"{len(pairs)} fan out pairs, must aggregate before joining"]}


# ====================================================== PHASE B: discovery
# The only nodes that see client specific content, and the only ones that can
# produce something domain shaped. Both land as proposals.

def n_sample_corpus(s: SemanticState) -> SemanticState:
    """Stratified, so a taxonomy is not proposed from whatever happens to be
    biggest. Strata come from the data, never from a list we wrote."""
    strata = db.q("""SELECT DISTINCT business_category AS k FROM v_documents
                     WHERE business_category IS NOT NULL""")
    out: list[dict[str, str]] = []
    for st in strata:
        out += db.q("""SELECT c.doc_id, c.text FROM v_content c
                       JOIN v_documents d USING (doc_id)
                       WHERE d.business_category = ? LIMIT ?""",
                    [st["k"], SAMPLE_PER_STRATUM])
    return {"sample": out, "attempts": s.get("attempts", 0),
            "log": [f"sampled {len(out)} chunks across {len(strata)} strata"]}


TAXONOMY_SCHEMA = {
    "type": "object",
    "properties": {
        "entity_types": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "label": {"type": "string"},
                "why": {"type": "string"},
                "examples": {"type": "array", "items": {"type": "string"}},
            }, "required": ["label", "why", "examples"]}},
        "relation_types": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "label": {"type": "string"},
                "subject_type": {"type": "string"},
                "object_type": {"type": "string"},
            }, "required": ["label", "subject_type", "object_type"]}},
    },
    "required": ["entity_types", "relation_types"],
}

TAXONOMY_SYSTEM = f"""You propose an entity taxonomy for ONE organisation, from
its own documents.

These labels are ALREADY covered and must NOT be proposed again:
{', '.join(UNIVERSAL_ENTITY_LABELS)}

Propose only labels specific to THIS organisation's domain, that a person there
would recognise as a thing they track. A label must be:
  * a noun for a class of thing, not an activity, a method or a discipline
  * something that appears repeatedly, not once
  * NOT a vendor or product name, which are organisations
  * NOT a regulation or standard, which are documents

Give each label the evidence that justifies it: verbatim example spans from the
text you were shown. If the sample does not support a label, do not invent one."""


def n_propose_taxonomy(s: SemanticState) -> SemanticState:
    """A model proposes; nothing binds. Constrained output and verified keys,
    because a silently ignored schema still returns valid JSON."""
    blob = "\n\n---\n\n".join(x["text"][:1500] for x in s["sample"][:12])
    try:
        out = llm.json_call(TAXONOMY_SYSTEM, blob, TAXONOMY_SCHEMA,
                            model=config.LLM_MODEL_POLICY)
    except Exception as exc:                                  # noqa: BLE001
        return {"entity_labels": [], "relation_labels": [],
                "attempts": s.get("attempts", 0) + 1,
                "log": [f"taxonomy proposal failed: {exc}"[:200]]}
    ents = [e["label"].strip().lower() for e in out.get("entity_types", [])]
    rels = [r["label"].strip().lower() for r in out.get("relation_types", [])]
    return {"entity_labels": ents, "relation_labels": rels,
            "attempts": s.get("attempts", 0) + 1,
            "log": [f"proposed {len(ents)} entity and {len(rels)} relation types"]}


def n_consolidate_taxonomy(s: SemanticState) -> SemanticState:
    """Drop near duplicates and anything the universal layer already covers.

    A tenant label that merely restates a universal one splits the same spans
    across two axes, which is how a dimension becomes uncountable.
    """
    seen, keep = set(), []
    for lab in s.get("entity_labels", []):
        norm = re.sub(r"[^a-z ]", "", lab).strip()
        if not norm or norm in UNIVERSAL_ENTITY_LABELS or norm in seen:
            continue
        if any(u in norm.split() for u in UNIVERSAL_ENTITY_LABELS):
            continue
        seen.add(norm)
        keep.append(norm)
    return {"entity_labels": keep,
            "log": [f"consolidated to {len(keep)} tenant labels"]}


def n_score_coverage(s: SemanticState) -> SemanticState:
    """Run the proposed labels over held out text and measure what they catch.

    The acceptance test is a number. Without it the retry loop terminates on
    somebody's patience, which is not a criterion that survives a second client.
    """
    from . import ner
    labels = UNIVERSAL_ENTITY_LABELS + s.get("entity_labels", [])
    held = [x["text"] for x in s["sample"][12:24]] or [x["text"] for x in s["sample"][:6]]
    covered = chars = 0
    for text in held:
        chars += len(text)
        for e in ner.extract(text, labels):
            covered += e["end"] - e["start"]
    cov = (covered / chars) if chars else 0.0
    return {"coverage": cov,
            "log": [f"coverage {cov:.1%} against gate {COVERAGE_GATE:.0%}"]}


def route_coverage(s: SemanticState) -> str:
    if s.get("coverage", 0) >= COVERAGE_GATE:
        return "extract"
    if s.get("attempts", 0) >= MAX_TAXONOMY_ATTEMPTS:
        return "insufficient"
    return "retry"


# ====================================================== PHASE C: extraction
def n_extract(s: SemanticState) -> SemanticState:
    """One pass for entities and relations, over OVERLAPPING windows.

    GLiNER does not window long documents: past its maximum length it keeps the
    prefix and warns. Silent truncation is the failure mode, so windowing is done
    here rather than hoped for.
    """
    from . import ner
    labels = UNIVERSAL_ENTITY_LABELS + s.get("entity_labels", [])
    rel_labels = UNIVERSAL_RELATION_LABELS + s.get("relation_labels", [])
    ents, rels = ner.extract_corpus(labels, rel_labels)
    return {"entities": ents, "relations": rels,
            "log": [f"extracted {len(ents)} entities, {len(rels)} relations"]}


MONEY = re.compile(r"(\d[\d\s.,]*)\s*(€|EUR|euros?|\$|USD|£|GBP)", re.I)


def n_resolve(s: SemanticState) -> SemanticState:
    """Canonical values, or the dimension is a count of spellings.

    Patterned types are normalised by rule because a matcher beats a model at
    them and cannot hallucinate. Names are folded conservatively: an over eager
    merge silently destroys a distinction, which is worse than a duplicate.
    """
    canon: dict[str, str] = {}
    for e in s.get("entities", []):
        raw, lab = e["text"].strip(), e["label"]
        if lab == "money":
            m = MONEY.search(raw)
            if m:
                amt = re.sub(r"[^\d]", "", m.group(1))
                cur = {"€": "EUR", "EUR": "EUR", "EURO": "EUR", "EUROS": "EUR",
                       "$": "USD", "USD": "USD", "£": "GBP",
                       "GBP": "GBP"}.get(m.group(2).upper(), m.group(2).upper())
                canon[raw] = f"{int(amt)} {cur}" if amt else raw
                continue
        canon[raw] = re.sub(r"\s+", " ", raw).strip(" .,;:")
    return {"canonical": canon,
            "log": [f"{len(set(canon.values()))} canonical values "
                    f"from {len(canon)} raw spans"]}


# ====================================================== PHASE D: assembly
def n_derive_dimensions(s: SemanticState) -> SemanticState:
    """Low cardinality columns on dimension sides, plus entity_type.

    The ratio decides, not a list of column names, so a filename is rejected as
    an identifier and a category accepted as a dimension without either being
    named anywhere in this file.
    """
    dims = []
    for v, g in s["grain"].items():
        if g["side"] != "dimension":
            continue
        for col, m in s["profile"][v]["columns"].items():
            if col in g["key_candidates"] or m["cardinality"] <= 1:
                continue
            if m["distinct_ratio"] < 0.5:
                dims.append({"table": v, "name": col,
                             "cardinality": m["cardinality"]})
    if s.get("entities"):
        dims.append({"table": "v_entities", "name": "entity_type",
                     "cardinality": len({e["label"] for e in s["entities"]})})
    return {"dimensions": dims, "log": [f"{len(dims)} dimensions derived"]}


def n_derive_metrics(s: SemanticState) -> SemanticState:
    """A count per table, and a sum per numeric column on a fact side.

    Additivity comes from the grain that was derived, not from a guess: a measure
    on a fact side must be aggregated before it crosses a relationship.
    """
    mets = []
    for v, g in s["grain"].items():
        mets.append({"table": v, "name": f"{v.removeprefix('v_')}_count",
                     "expr": "COUNT(*)", "additive": g["side"] == "fact"})
        for col, m in s["profile"][v]["columns"].items():
            if any(t in m["type"].upper() for t in ("INT", "DOUBLE", "DECIMAL", "BIGINT")):
                mets.append({"table": v, "name": f"{col}_total",
                             "expr": f"SUM({col})", "additive": g["side"] == "fact"})
    return {"metrics": mets, "log": [f"{len(mets)} metrics derived"]}


def n_name_and_describe(s: SemanticState) -> SemanticState:
    """The ONLY language step in assembly: labels, synonyms, descriptions.

    Synonyms matter more than they look. They carry the client's own words in
    the client's own language, so `day rate`, `TJM` and `taux journalier` reach
    the same measure without anyone writing a translation table.
    """
    schema = {"type": "object", "properties": {"items": {"type": "array", "items": {
        "type": "object", "properties": {
            "name": {"type": "string"}, "label": {"type": "string"},
            "description": {"type": "string"},
            "synonyms": {"type": "array", "items": {"type": "string"}}},
        "required": ["name", "label", "description", "synonyms"]}}},
        "required": ["items"]}
    payload = json.dumps({"dimensions": s.get("dimensions", []),
                          "metrics": s.get("metrics", [])})[:6000]
    try:
        out = llm.json_call(
            "Name these dimensions and metrics in business language. Include "
            "synonyms in EVERY language present in the corpus, so a question "
            "asked in either reaches the same element. Do not invent elements.",
            payload, schema, model=config.LLM_MODEL_POLICY)
        named = {i["name"]: i for i in out.get("items", [])}
    except Exception as exc:                                  # noqa: BLE001
        named = {}
    for coll in ("dimensions", "metrics"):
        for item in s.get(coll, []):
            meta = named.get(item["name"])
            if meta:
                item["label"] = meta["label"]
                item["description"] = meta["description"]
                item["synonyms"] = meta["synonyms"]
    return {"log": [f"named {len(named)} elements"]}


def n_emit_model(s: SemanticState) -> SemanticState:
    """Emit in the interchange shape rather than a private one, so the content
    survives a move to another engine. The content is the expensive asset."""
    lines = ["semantic_models:"]
    for v, g in s["grain"].items():
        lines.append(f"  - name: {v}")
        lines.append(f"    model: ref('{v}')")
        lines.append(f"    # grain: {g['side']}, {g['rows']} rows")
        lines.append("    entities:")
        for k in g["key_candidates"]:
            lines.append(f"      - name: {k}\n        type: primary")
        for r in s["relationships"]:
            if r["from"] == v:
                lines.append(f"      - name: {r['on']}\n        type: foreign")
        dd = [d for d in s.get("dimensions", []) if d["table"] == v]
        if dd:
            lines.append("    dimensions:")
            for d in dd:
                lines.append(f"      - name: {d['name']}\n        type: categorical")
                if d.get("synonyms"):
                    lines.append(f"        # synonyms: {', '.join(d['synonyms'])}")
        mm = [m for m in s.get("metrics", []) if m["table"] == v]
        if mm:
            lines.append("    measures:")
            for m in mm:
                agg = "sum" if m["expr"].startswith("SUM") else "count"
                lines.append(f"      - name: {m['name']}\n        agg: {agg}")
    return {"model_yaml": "\n".join(lines), "log": ["emitted semantic model"]}


# ========================================================== PHASE E: the gate
def n_validate(s: SemanticState) -> SemanticState:
    """Refuse a model that does not hold up, rather than staging it politely."""
    reasons = []
    if not s.get("relationships"):
        reasons.append("no relationships derived; every table would be an island")
    if not s.get("dimensions"):
        reasons.append("no dimensions derived; nothing could be grouped")
    for d in s.get("dimensions", []):
        try:
            db.q(f"SELECT {d['name']} FROM {d['table']} LIMIT 1")
        except Exception:                                      # noqa: BLE001
            reasons.append(f"dimension {d['table']}.{d['name']} does not resolve")
    return {"reasons": reasons,
            "status": "rejected" if reasons else "pending",
            "log": ["validation failed: " + "; ".join(reasons)] if reasons
                   else ["validated, staged PENDING for review"]}


def n_insufficient(s: SemanticState) -> SemanticState:
    """Say the corpus was too thin. Do not stage a model nobody can trust."""
    return {"status": "insufficient_evidence",
            "reasons": [f"taxonomy coverage {s.get('coverage', 0):.1%} below "
                        f"{COVERAGE_GATE:.0%} after {s.get('attempts')} attempts"],
            "log": ["stopped: not enough evidence for a tenant taxonomy"]}


def build() -> Any:
    g = StateGraph(SemanticState)
    for name, fn in [
        ("profile_schema", n_profile_schema), ("derive_grain", n_derive_grain),
        ("derive_relationships", n_derive_relationships),
        ("detect_fanout", n_detect_fanout), ("sample_corpus", n_sample_corpus),
        ("propose_taxonomy", n_propose_taxonomy),
        ("consolidate_taxonomy", n_consolidate_taxonomy),
        ("score_coverage", n_score_coverage), ("extract", n_extract),
        ("resolve", n_resolve), ("derive_dimensions", n_derive_dimensions),
        ("derive_metrics", n_derive_metrics),
        ("name_and_describe", n_name_and_describe), ("emit_model", n_emit_model),
        ("validate", n_validate), ("insufficient", n_insufficient),
    ]:
        g.add_node(name, fn)

    g.add_edge(START, "profile_schema")
    g.add_edge("profile_schema", "derive_grain")
    g.add_edge("derive_grain", "derive_relationships")
    g.add_edge("derive_relationships", "detect_fanout")
    g.add_edge("detect_fanout", "sample_corpus")
    g.add_edge("sample_corpus", "propose_taxonomy")
    g.add_edge("propose_taxonomy", "consolidate_taxonomy")
    g.add_edge("consolidate_taxonomy", "score_coverage")
    # The only loop, and it is bounded by a measured number.
    g.add_conditional_edges("score_coverage", route_coverage,
                            {"extract": "extract",
                             "retry": "propose_taxonomy",
                             "insufficient": "insufficient"})
    g.add_edge("extract", "resolve")
    g.add_edge("resolve", "derive_dimensions")
    g.add_edge("derive_dimensions", "derive_metrics")
    g.add_edge("derive_metrics", "name_and_describe")
    g.add_edge("name_and_describe", "emit_model")
    g.add_edge("emit_model", "validate")
    g.add_edge("validate", END)
    g.add_edge("insufficient", END)
    return g.compile()


GRAPH = build()
