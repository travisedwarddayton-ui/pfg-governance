#!/usr/bin/env python3
"""Verify that docs/analysis/ is comprehensive and that every citation is real.

Two different things are checked, and the first one is the one that matters.

CITATIONS. Every blockquote in the analysis is attributed to a named source file
on the line above it. This re-reads that file's extracted text out of the
database and asserts the quotation is a verbatim substring of it. A citation that
has drifted into a paraphrase fails here. This is the check that stops the
analysis becoming a document that cites itself.

COVERAGE. Then the structural properties: every pain has evidence, every
requirement traces to a pain and to a source, every corpus document is either
cited or explicitly accounted for, and the five transversal irritants and six
Pareto initiatives named in the client's own synthesis are all represented.

Runs against a read only snapshot taken inside the container, so it cannot touch
the live database.

    python3 tests/verify_analysis.py
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unicodedata

CONTAINER = os.getenv("PFG_CONTAINER", "pfg-governance")
DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "analysis")

# The index and the corpus inventory make no claims, so they cite nothing.
EXEMPT = {"README.md", "VERIFICATION.md", "CORPUS.md"}

PASS, FAIL = [], []


def ck(name: str, ok: bool, detail: str = "") -> None:
    (PASS if ok else FAIL).append(name)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n          {detail}" if not ok and detail else ""))


def norm(s: str) -> str:
    """Compare on content, not on layout.

    The PDF extraction wraps mid sentence, so a quotation that reads as one line
    in the analysis is several lines in the database. Curly quotes and
    non-breaking spaces also differ between the two. Normalise both sides.
    """
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("’", "'").replace("‘", "'")
    s = s.replace("“", '"').replace("”", '"')
    s = s.replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def corpus_text() -> dict[str, str]:
    """filename -> all extracted text, read from a snapshot inside the container."""
    script = r'''
import duckdb, json, os
os.makedirs("/tmp/vsnap", exist_ok=True)
for f in ("pfg.duckdb", "pfg.duckdb.wal"):
    src = "/data/duckdb/" + f
    if os.path.exists(src):
        open("/tmp/vsnap/" + f, "wb").write(open(src, "rb").read())
con = duckdb.connect("/tmp/vsnap/pfg.duckdb")
rows = con.execute("""
    SELECT d.filename, string_agg(k.text, chr(10) ORDER BY k.seq)
    FROM documents d JOIN doc_chunks k USING (doc_id) GROUP BY 1
""").fetchall()
print(json.dumps(dict(rows)))
'''
    out = subprocess.run(["sudo", "docker", "exec", "-i", CONTAINER, "python3", "-c", script],
                         capture_output=True, text=True)
    if out.returncode != 0:
        print("could not read the corpus:", out.stderr[-400:], file=sys.stderr)
        sys.exit(2)
    import json
    return json.loads(out.stdout)


def analysis_files() -> list[tuple[str, str]]:
    found = []
    for root, _, files in os.walk(DOCS):
        for f in sorted(files):
            if f.endswith(".md"):
                path = os.path.join(root, f)
                found.append((os.path.relpath(path, DOCS), open(path).read()))
    return sorted(found)


# A quotation is a blockquote; its source is the bolded filename most recently
# seen above it, or the filename named inline in the surrounding prose.
CITE = re.compile(r"\*\*([^*\n]+\.(?:pdf|pptx|docx))\*\*", re.I)
QUOTE = re.compile(r"^> (.+)$", re.M)


def citations(body: str) -> list[tuple[str, str]]:
    out, current = [], None
    for line in body.split("\n"):
        m = CITE.search(line)
        if m:
            current = m.group(1).strip()
        q = re.match(r"^> (.+)$", line)
        if q and current:
            out.append((current, q.group(1).strip()))
    return out


def main() -> int:
    text = corpus_text()
    files = analysis_files()
    print(f"\n{len(files)} analysis files, {len(text)} documents in the corpus\n")

    # ---------------------------------------------------------- citations
    print("--- every quotation resolves to its source document ---")
    total, bad = 0, []
    for rel, body in files:
        for src, quote in citations(body):
            total += 1
            if src not in text:
                bad.append((rel, src, quote, "no such document in the corpus"))
            elif norm(quote) not in norm(text[src]):
                bad.append((rel, src, quote, "not found in that document"))
    ck(f"{total} quotations, all verbatim", not bad,
       "\n          ".join(f"{r}: [{s}] {q[:60]!r} -> {why}" for r, s, q, why in bad[:8]))
    ck("every file carries at least one citation",
       all(citations(b) for r, b in files if r not in EXEMPT),
       ", ".join(r for r, b in files if r not in EXEMPT and not citations(b)))

    # ---------------------------------------------------------- structure
    print("\n--- structure ---")
    pains = {r.split("/")[-1][:-3] for r, _ in files if r.startswith("pains/")}
    reqs = {r.split("/")[-1][:-3] for r, _ in files if r.startswith("requirements/")}
    ck(f"{len(pains)} pain documents", len(pains) >= 15, str(sorted(pains)))
    ck(f"{len(reqs)} requirement documents", len(reqs) >= 15, str(sorted(reqs)))
    ck("objective document present", any(r == "OBJECTIVE.md" for r, _ in files))
    ck("corpus document present", any(r == "CORPUS.md" for r, _ in files))

    bodies = dict(files)
    missing_cost = [p for p in sorted(pains) if "## What it costs" not in bodies[f"pains/{p}.md"]]
    ck("every pain states what it costs", not missing_cost, str(missing_cost))
    missing_ev = [p for p in sorted(pains) if not citations(bodies[f"pains/{p}.md"])]
    ck("every pain carries evidence", not missing_ev, str(missing_ev))
    # An empty section renders fine and says nothing. Check the prose is there,
    # not merely the heading: the first draft shipped 19 empty Disposition blocks.
    empty = [p for p in sorted(pains)
             if not re.search(r"## Disposition\n\n\S", bodies[f"pains/{p}.md"])]
    ck("every pain states its disposition", not empty, str(empty))
    missing_verify = [q for q in sorted(reqs) if "## How to verify it" not in bodies[f"requirements/{q}.md"]]
    ck("every requirement says how to verify it", not missing_verify, str(missing_verify))
    missing_status = [q for q in sorted(reqs) if "## Status" not in bodies[f"requirements/{q}.md"]]
    ck("every requirement declares its status", not missing_status, str(missing_status))

    # ------------------------------------------------------- traceability
    print("\n--- traceability, both directions ---")
    orphan_req = [q for q in sorted(reqs)
                  if not re.search(r"\(\.\./pains/PAIN-\d+\.md\)", bodies[f"requirements/{q}.md"])]
    ck("every requirement traces to a pain", not orphan_req, str(orphan_req))
    linked = set()
    for q in reqs:
        linked |= set(re.findall(r"\.\./pains/(PAIN-\d+)\.md", bodies[f"requirements/{q}.md"]))
    unlinked = sorted(pains - linked)
    # Not a failure. An unanswered pain is a finding, provided it is declared.
    # Check the DECLARATION section, not the whole file. Every pain appears in the
    # traceability table, so "is the id anywhere in the README" is satisfied by
    # the table alone and would pass even when the declaration omits a pain. It
    # did exactly that on the first run.
    readme = bodies["README.md"]
    section = readme.split("## What this analysis does not claim")[-1]
    declared = all(u in section for u in unlinked)
    ck(f"{len(unlinked)} pains have no requirement, and all are declared in the index",
       declared, f"undeclared: {[u for u in unlinked if u not in section]}")
    if unlinked:
        print(f"          out of scope by design: {', '.join(unlinked)}")

    # -------------------------------------------------- corpus coverage
    print("\n--- corpus coverage ---")
    cited_docs = set()
    for _, body in files:
        cited_docs |= {s for s, _ in citations(body)}
    uncited = sorted(set(text) - cited_docs)
    accounted = [d for d in uncited if d in bodies["CORPUS.md"]]
    ck(f"{len(cited_docs)} of {len(text)} documents cited as evidence", len(cited_docs) >= 12)
    ck("every uncited document is accounted for in CORPUS.md",
       len(accounted) == len(uncited), f"unaccounted: {[d for d in uncited if d not in accounted]}")
    if uncited:
        print(f"          cited by name only: {len(uncited)} ({', '.join(d[:38] for d in uncited)})")

    # ----------------------------------- the client's own problem list
    print("\n--- the five transversal irritants the client named ---")
    IRRITANTS = {
        "doubles saisies": "PAIN-01",
        "latence des indicateurs": "PAIN-02",
        "shadow spreadsheets": "PAIN-03",
        "base de connaissances éparse": "PAIN-04",
        "usage ia non gouverné": "PAIN-05",
    }
    pareto = norm(text["Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx"])
    for fr, pid in IRRITANTS.items():
        ck(f"{fr} -> {pid}", norm(fr) in pareto and f"pains/{pid}.md" in bodies)

    print("\n--- the six Pareto initiatives ---")
    INITIATIVES = ["Agent IA Commercial", "Automatisation Factures Fournisseurs",
                   "Plateforme IA Générative Centralisée", "Support Client IA",
                   "Tableau de Bord IA Unifié", "Orchestration Formation et Onboarding"]
    for init in INITIATIVES:
        ck(f"{init} is in the corpus", norm(init) in pareto)
    all_analysis = "\n".join(b for _, b in files)
    ck("the two top ranked initiatives are addressed as a scope boundary",
       "REQ-15" in all_analysis and "transactional" in all_analysis.lower())

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
