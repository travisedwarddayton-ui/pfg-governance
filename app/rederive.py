"""Re-derive classification and entities for documents already in the corpus.

WHEN THIS IS LEGITIMATE, AND WHEN IT IS NOT

The database is the system of record and nothing may write an opinion into it.
This is not an opinion. The chunks are the primary source, they are unchanged,
and this re-runs the same pipeline nodes over them with a corrected prompt and a
controlled vocabulary. It re-derives; it does not invent.

It exists because the vocabulary fix cannot be demonstrated on data classified
before the fix. Re-uploading is not the route: the object key is the content
hash, so the pipeline correctly refuses the file as a duplicate.

Every run is written to the audit journal with a reason, per document, so the
change is visible as an operation rather than appearing as if the corpus had
always said this.

    python3 -m app.rederive --dry-run
    python3 -m app.rederive --reason "REQ-12 controlled vocabulary"
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from . import config, db, llm, vocabulary


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def documents() -> list[dict]:
    return db.q("""
        SELECT d.doc_id, d.filename, c.business_category AS old_category,
               (SELECT count(*) FROM doc_chunks k WHERE k.doc_id = d.doc_id) AS n_chunks
        FROM documents d LEFT JOIN doc_classification c USING (doc_id)
        WHERE d.status = 'ready'
        ORDER BY d.filename
    """)


def chunks_for(doc_id: str) -> list[str]:
    return [r["text"] for r in db.q(
        "SELECT text FROM doc_chunks WHERE doc_id = ? ORDER BY seq", [doc_id])]


def rederive_one(doc: dict, dry_run: bool, on_progress=None) -> dict:
    chunks = chunks_for(doc["doc_id"])
    if not chunks:
        return {"skipped": "no chunks"}

    # Category: reclassify only if the stored value is outside the vocabulary.
    # A document already carrying a canonical tag does not need a model call.
    canon, coerced = vocabulary.canonical_category(doc["old_category"])
    result = {"old_category": doc["old_category"], "new_category": canon,
              "category_changed": coerced}

    counts, st = ({}, {"windows": 0, "ok": 0, "failed": 0, "retried": 0, "conflicts": 0})
    if not dry_run:
        counts, st = vocabulary.extract_windowed(
            chunks, doc["filename"], llm.entities,
            window=max(1, config.MAX_CHUNKS_TO_CLASSIFY),
            max_windows=config.MAX_ENTITY_WINDOWS,
            on_progress=on_progress)
    result.update(chunks=len(chunks), entities=len(counts), **st)

    # NEVER leave stale rows behind a silent failure.
    #
    # The previous version wrote only `if counts`, so a document whose every
    # window failed kept its old entities and the job still reported done. Five
    # documents kept rows under retired type names through two full re-derivations
    # while the summary said 354 entities and looked like success. Data that is
    # known to be wrong and is quietly preserved is worse than data that is
    # missing, because only one of the two is visible.
    if not dry_run and st["ok"] == 0 and st["windows"]:
        result["stale"] = True
        result["error"] = (f"every window failed after {st['retried']} split retries, "
                           f"rows left untouched")
        return result
    db.execute("DELETE FROM doc_entities WHERE doc_id = ?", [doc["doc_id"]])
    for (etype, value), n in counts.items():
        db.execute("INSERT INTO doc_entities VALUES (?,?,?,?)",
                   [doc["doc_id"], etype, value, n])
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--reason", default="controlled vocabulary applied to existing corpus")
    args = ap.parse_args()

    docs = documents()
    print(f"{len(docs)} ready documents\n")
    changed_cat, total_ents = 0, 0
    for d in docs:
        r = rederive_one(d, args.dry_run)
        if r.get("skipped"):
            print(f"  skip   {d['filename'][:52]:<52} {r['skipped']}")
            continue
        mark = "CAT" if r["category_changed"] else "   "
        cat = (f"{r['old_category']} -> {r['new_category']}"
               if r["category_changed"] else r["new_category"])
        print(f"  {mark}    {d['filename'][:52]:<52} {r['entities']:>4} ents "
              f"from {r['windows']} win / {r['chunks']} chunks   {cat}")
        changed_cat += 1 if r["category_changed"] else 0
        total_ents += r["entities"]
        if not args.dry_run:
            db.audit("corpus.rederive", "maintenance", d["doc_id"],
                     {"reason": args.reason, "category": cat,
                      "entities": r["entities"], "windows": r["windows"]})

    print(f"\n{changed_cat} categories canonicalised, {total_ents} entities")
    if args.dry_run:
        print("DRY RUN, nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
