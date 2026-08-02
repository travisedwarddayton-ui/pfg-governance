# Verification

The question this file answers is whether the analysis is comprehensive, and
whether it is true. Those are different, and the second one is harder, so it is
checked mechanically rather than asserted.

Run it:

```
python3 tests/verify_analysis.py
```

## What is checked

**Every quotation is re-read out of the database.** Each blockquote in these
{len(P) + len(R) + 3} files is attributed to a named source document. The
verifier pulls that document's extracted text from the corpus and asserts the
quotation is a verbatim substring, after normalising whitespace, curly quotes
and unicode form on both sides. A citation cannot decay into a paraphrase
without failing.

This is the check that matters, because the standing rule on this project is
that a prior deliverable is never a source. Re-deriving from the corpus is only
meaningful if the derivation is enforced.

**Structure.** Every pain states what it costs and carries evidence. Every
requirement states how it would be verified and declares its build status.

**Traceability in both directions.** Every requirement traces to at least one
pain. Every pain either traces to a requirement or is listed in the index as out
of scope, with the reason.

**Corpus coverage.** Every document in the corpus is either cited as evidence or
accounted for in [CORPUS.md](CORPUS.md) with the reason it is not.

**The client's own problem list.** The five transversal irritants named in the
Pareto synthesis are each matched to a pain, and the string is confirmed present
in the deck. The six Pareto initiatives are each confirmed present, and the two
top ranked ones are confirmed to be addressed as a declared scope boundary
rather than silently omitted.

## What this found in the first draft

Two real defects, both in work produced for this analysis, both caught by the
citation check rather than by review.

**A quotation that was not in the corpus.** The first draft of
[OBJECTIVE.md](OBJECTIVE.md) carried the phrase `constats bons, préconisations
irréalistes` as a characterisation of how a previous audit was received. It does
not appear anywhere in the twenty one documents. It came from an earlier
deliverable, which is precisely the failure mode the rule against sourcing from
prior work exists to prevent. It is gone, replaced by what the corpus does say
about the previous audits, which is more specific and better evidenced.

**Seven quotations attributed to the wrong document.** Also in OBJECTIVE.md,
several quotations from the IT synthesis and the Pareto deck sat under a heading
whose last named source was the contract. The quotations were real; the
attribution was wrong. Every section now names its source before quoting it.

Both were found because the check is mechanical. Neither would have been found
by reading, because both read perfectly well.

## Known limits of this verification

It checks that a quotation exists in the document it is attributed to. It does
not check that the quotation is representative of that document, that the gloss
beneath it is a fair reading, or that the pain it supports is correctly bounded.
Those remain matters of judgement, and the glosses are written so a reader can
disagree with them against the same evidence.

It also cannot check the four omissions recorded in [CORPUS.md](CORPUS.md).
Where the corpus is silent, this analysis is silent, and says so.

---

{len(P)} pains, {len(R)} requirements, one objective, {len(CORPUS)} documents.
