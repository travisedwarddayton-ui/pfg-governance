"""Controlled vocabularies, and the one place a value is allowed to become canonical.

WHY THIS MODULE EXISTS

`personal_data_types` was already pinned to a fixed list, and config.py explains
why in a comment worth repeating: the classifier and the policy compiler are two
separate model calls, so if both emit free text the tags never align, and a rule
that says "health" silently fails to match a document tagged "medical_conditions".

That principle was correct and was applied to two dimensions out of four.
`business_category` was left as free text with example values in the prompt, and
the live corpus duly holds both `information_technology` and `IT` for the same
kind of document, so any count grouped by category is wrong. `entity_type` had a
closed enum but only two of its nine labels were ever defined to the model, and
the model duly used two of nine.

So this module does three things:

  1. Declares every vocabulary in one place, as a UNIVERSAL core plus a TENANT
     extension. The core generalises to any business. The extension is data, not
     code, so a second client does not fork the engine to get its own nouns.
  2. Defines every label. A label the prompt does not explain is a label the
     model will misuse, and constrained decoding cannot save you: it guarantees a
     value from the list, not the right one.
  3. Canonicalises at the write boundary and says whether it had to. A value that
     was coerced is a signal about the model or the prompt, not something to
     swallow silently.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

# --------------------------------------------------------------- business category
# Core categories that exist in essentially every organisation. Deliberately
# coarse: a taxonomy fine enough to be interesting is a taxonomy too fine to be
# applied consistently by anyone, model or human.
UNIVERSAL_CATEGORIES: dict[str, str] = {
    "commercial": "Sales, pipeline, customer relationships, quotations, orders.",
    "finance": "Accounting, treasury, budgets, invoicing, payroll, tax.",
    "legal": "Contracts, terms, disputes, regulatory and compliance matters.",
    "marketing": "Campaigns, brand, content, acquisition, communications.",
    "operations": "Delivery, logistics, supply chain, equipment, facilities.",
    "people": "Recruitment, employment, training of staff, internal HR matters.",
    "information_technology": "Systems, infrastructure, software, security, data.",
    "strategy": "Direction, planning, governance, board and executive material.",
    "product": "The goods or services the organisation sells, and their design.",
    "unclassified": "Could not be determined. Never guess in order to avoid this.",
}

# Nouns this tenant uses that the universal set does not carry. Data, not code.
# Override with TENANT_CATEGORIES as a JSON object of {name: definition}.
TENANT_CATEGORIES: dict[str, str] = json.loads(os.getenv("TENANT_CATEGORIES", json.dumps({
    "training": "Courses, certifications, instructor and trainee records, Qualiopi "
                "and DREETS evidence. Distinct from `people`, which is internal HR.",
    "audiovisual": "Video and audio production, creative assets, rushes and edits.",
}))) if os.getenv("TENANT_CATEGORIES", "").strip() != "off" else {}

CATEGORIES: dict[str, str] = {**UNIVERSAL_CATEGORIES, **TENANT_CATEGORIES}

# Values seen in the wild that mean an existing category. Left hand side is
# normalised (lowercase, non alphanumerics collapsed to underscore) before lookup.
# This is how the live defect is repaired without inventing a new fact: `it` and
# `information_technology` were always the same category, recorded two ways.
CATEGORY_SYNONYMS: dict[str, str] = {
    "it": "information_technology",
    "information_systems": "information_technology",
    "systemes_d_information": "information_technology",
    "dsi": "information_technology",
    "tech": "information_technology",
    "supply_chain": "operations",
    "logistics": "operations",
    "logistique": "operations",
    "equipment": "operations",
    "equipements": "operations",
    "hr": "people",
    "rh": "people",
    "human_resources": "people",
    "sales": "commercial",
    "commerce": "commercial",
    "communication": "marketing",
    "comms": "marketing",
    "juridique": "legal",
    "compliance": "legal",
    "formation": "training",
    "accounting": "finance",
    "daf": "finance",
    "executive": "strategy",
    "governance": "strategy",
}

# ------------------------------------------------------------------- entity type
# The failure this replaces: `club` was carrying Les Mills, HBX, Jobifit and
# DEV-ID Marseille, which are brands and companies, and `programme` was carrying
# Microsoft Teams, Power Automate and Salesforce, which are software. Both labels
# were being used for the thing next to them in meaning, because the other seven
# labels were never explained. Every label below carries a definition and, where
# it is easily confused with a neighbour, an explicit boundary.
UNIVERSAL_ENTITY_TYPES: dict[str, str] = {
    "person": "A named individual human being. Not a job title on its own.",
    "organisation": "A company, institution, brand, department or legal entity. "
                    "Use this for software VENDORS, not for their software.",
    "system": "A named software product, platform or application, for example a "
              "CRM or an accounting package. Use this, never `product`, for "
              "software the organisation USES rather than sells.",
    "location": "A place: country, city, address, site or venue.",
    "date": "A specific date, period or deadline.",
    "money": "A monetary amount, price, budget or rate, with or without currency.",
    "product": "A good or service the organisation SELLS. Not software it uses.",
    "role": "A named job title, function or responsibility.",
    "document": "A named contract, policy, standard, report or regulation, for "
                "example a certification scheme or a named annex.",
    # Added after measuring: `other` held 32% of a 3,975 row corpus, and reading
    # it showed the escape hatch was not being abused, it was being used
    # correctly for things the vocabulary had no name for. ROI, RGPD, SLA,
    # gouvernance, traçabilité, rapprochement bancaire, latence des indicateurs.
    # A consulting corpus is mostly abstract nouns, and they are the business
    # vocabulary a semantic layer is supposed to map, not noise to bury.
    # Both generalise: every organisation has concepts and measures.
    "concept": "A named business idea, practice, discipline or topic, for example "
               "governance, traceability, reconciliation, or a named regulation "
               "such as GDPR. Not a thing you can point at. If it is measured, "
               "use `metric` instead.",
    "metric": "A named measure, indicator or ratio, for example processing time, "
              "churn rate, return on investment or a named KPI. The NAME of the "
              "measure, not its value: an amount of money is `money`.",
    "other": "A named thing that fits none of the above. Use sparingly, and never "
             "for a concept or a measure now that those have their own types.",
}

# `programme` and `club` were the first names for these two and both were wrong,
# in a way that only showed once the corpus was re-extracted and measured.
# `programme` collides with "program", so the model filed Salesforce, Azure AD and
# Adobe Firefly under it: 223 rows, the single largest defect left after the
# vocabulary was closed. `club` collides with the generic sense of an
# organisation, and collected Synology, AWS and LinkedIn. A label that has to be
# argued out of a wrong reading in the prompt is a label that should be renamed,
# because the prompt competes with the word and the word usually wins.
TENANT_ENTITY_TYPES: dict[str, str] = json.loads(os.getenv("TENANT_ENTITY_TYPES", json.dumps({
    "club_site": "One physical fitness club, gym or studio: a CUSTOMER or partner "
                 "site, usually with a town or a street in its name. Not a brand "
                 "and not a company. `Les Mills` is an organisation; `Fitness "
                 "Park Lyon Part-Dieu` is a club_site.",
    "class_format": "A named group exercise or training class delivered to members "
                    "in a club, for example BODYPUMP or Aquadynamic. It is a thing "
                    "a person attends. NEVER software, a platform or an IT product: "
                    "those are `system`, whatever they are called.",
}))) if os.getenv("TENANT_ENTITY_TYPES", "").strip() != "off" else {}

ENTITY_TYPES: dict[str, str] = {**UNIVERSAL_ENTITY_TYPES, **TENANT_ENTITY_TYPES}

ENTITY_SYNONYMS: dict[str, str] = {
    "org": "organisation", "organization": "organisation", "company": "organisation",
    "brand": "organisation", "entity": "organisation",
    "software": "system", "application": "system", "app": "system",
    "tool": "system", "platform": "system", "technology": "system",
    "place": "location", "city": "location", "country": "location",
    "amount": "money", "price": "money", "cost": "money", "currency": "money",
    "individual": "person", "people": "person", "name": "person",
    "title": "role", "job": "role", "position": "role",
    "contract": "document", "policy": "document", "regulation": "document",
    "standard": "document", "certification": "document",
    # Retired names. Kept so historical rows and hand written rules still resolve.
    "club": "club_site", "site": "club_site", "gym": "club_site",
    "programme": "class_format", "program": "class_format", "course": "class_format",
    "class": "class_format", "format": "class_format",
    "time": "date", "period": "date", "deadline": "date",
    "topic": "concept", "practice": "concept", "discipline": "concept",
    "idea": "concept", "term": "concept", "regulation_concept": "concept",
    "kpi": "metric", "indicator": "metric", "measure": "metric",
    "ratio": "metric", "rate": "metric", "score": "metric",
}


# Opaque machine identifiers are not entities in any sense a reader cares about.
# A Docusign envelope GUID was sitting in the corpus as a top `other` value.
_JUNK = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f-]{8,}$|^[0-9A-Fa-f]{24,}$|^[\d\s.,%-]+$")


def is_junk_value(value: str) -> bool:
    """True for values that carry no meaning on their own: GUIDs, long hex,
    bare numbers. Filtered at the extraction boundary rather than left to
    clutter the type that means "we could not tell"."""
    v = str(value or "").strip()
    return not v or len(v) < 2 or bool(_JUNK.match(v))


def _norm(value: str) -> str:
    """Fold to a comparable key: unaccented, lowercase, underscore separated."""
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s


def _canonical(value: str, allowed: dict[str, str], synonyms: dict[str, str],
               fallback: str) -> tuple[str, bool]:
    """Return (canonical value, whether the input had to be changed).

    Fails to `fallback` rather than passing an unknown value through. An unknown
    category that reaches the database is a rule that will not fire, and a rule
    that does not fire is a governance control that is not running.
    """
    key = _norm(value)
    if not key:
        return fallback, True
    if key in allowed:
        return key, key != str(value)
    if key in synonyms:
        return synonyms[key], True
    # A compound like "sales_and_marketing" resolves if exactly one member matches.
    parts = {synonyms.get(p, p) for p in key.split("_")}
    hits = parts & set(allowed)
    if len(hits) == 1:
        return hits.pop(), True
    return fallback, True


def canonical_category(value: str) -> tuple[str, bool]:
    return _canonical(value, CATEGORIES, CATEGORY_SYNONYMS, "unclassified")


def canonical_entity_type(value: str) -> tuple[str, bool]:
    return _canonical(value, ENTITY_TYPES, ENTITY_SYNONYMS, "other")


# Specific beats generic when windows disagree. `other` is always the loser: a
# window that could not decide should not outvote one that could.
TYPE_PRIORITY = ["person", "organisation", "system", "class_format", "club_site",
                 "product", "document", "role", "money", "date", "location",
                 "metric", "concept", "other"]


def reconcile_types(counts: dict[tuple[str, str], int]) -> tuple[dict[tuple[str, str], int], int]:
    """Collapse each value to a single type, and report how many disagreed.

    Entity extraction runs per window, and nothing used to reconcile across them,
    so `Power BI` could be a system in one window and a class_format in the next
    and BOTH rows were kept. Six percent of distinct values carried conflicting
    types that way. A downstream rule keyed on the type then matches or misses
    depending on which row it happens to read, which is the same class of failure
    an open vocabulary causes, arriving by a different route.

    Majority across windows wins. A tie goes to the more specific type.
    """
    by_value: dict[str, dict[str, int]] = {}
    for (etype, value), n in counts.items():
        by_value.setdefault(value, {})[etype] = by_value.setdefault(value, {}).get(etype, 0) + n
    out: dict[tuple[str, str], int] = {}
    conflicts = 0
    for value, types in by_value.items():
        if len(types) > 1:
            conflicts += 1
        best = max(types.items(),
                   key=lambda kv: (kv[1], -TYPE_PRIORITY.index(kv[0])
                                   if kv[0] in TYPE_PRIORITY else -99))
        out[(best[0], value)] = sum(types.values())
    return out, conflicts


def category_prompt() -> str:
    return "\n".join(f"  {k:<24}{v}" for k, v in CATEGORIES.items())


def entity_prompt() -> str:
    return "\n".join(f"  {k:<14}{v}" for k, v in ENTITY_TYPES.items())


def extract_windowed(chunks, filename, extractor, window, max_windows,
                     on_progress=None):
    """Run `extractor` over the whole document in windows, halving on failure.

    Shared by the ingest graph and the re-derivation so the two cannot drift; a
    hand copied window loop in two places is what let the validator and the
    matcher disagree about conditions earlier in this same change.

    A window that fails to parse is retried as two halves rather than abandoned.
    The failures were entity DENSITY, not document length: a 24k character price
    list yields hundreds of product names and truncates the JSON whatever the
    token budget is, while a 24k character narrative parses fine. Halving attacks
    the density; raising max_tokens only moves the cliff.

    `on_progress` is called after every window with (done, total). A caller that
    only learns of progress when the whole document finishes cannot tell a slow
    document from a wedged one, which is exactly the position this left an
    operator in: the only way to distinguish them was to go and look at the GPU.

    Returns (counts, stats).
    """
    windows = [chunks[i:i + window] for i in range(0, len(chunks), window)][:max_windows]
    counts: dict[tuple[str, str], int] = {}
    ok = failed = retried = 0
    queue = [(w, 0) for w in windows]
    while queue:
        w, depth = queue.pop(0)
        try:
            for e in extractor("\n\n".join(w), filename):
                etype, _ = canonical_entity_type(e.get("type", "other"))
                value = (e.get("value") or "").strip()[:200]
                if value and not is_junk_value(value):
                    counts[(etype, value)] = counts.get((etype, value), 0) + 1
            ok += 1
        except Exception:                                 # noqa: BLE001
            # One split only. Below that the window is a single chunk and the
            # problem is the chunk, not the batching.
            if depth < 2 and len(w) > 1:
                mid = len(w) // 2
                queue.insert(0, (w[mid:], depth + 1))
                queue.insert(0, (w[:mid], depth + 1))
                retried += 1
            else:
                failed += 1
        if on_progress:
            # Emitted whether the window succeeded, split or failed. A heartbeat
            # that only ticks on success goes quiet exactly when something is
            # going wrong, which is when it is most needed.
            on_progress(ok + failed, len(windows) + retried)
    counts, conflicts = reconcile_types(counts)
    return counts, {"windows": len(windows), "ok": ok, "failed": failed,
                    "retried": retried, "conflicts": conflicts}
