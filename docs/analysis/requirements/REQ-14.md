# REQ-14 Say what was withheld

## Requirement

When policy or an exclusion removes material from an answer, the answer says so rather
than quietly returning less.

## Why

Silent truncation is the failure mode that destroys trust in a governed corpus, because
the reader cannot distinguish absence of evidence from evidence withheld.

## Evidence

**Jobifit-Planet-Fitness-Formation.pdf**

> sans validation systématique des sorties

The ungoverned pattern is unvalidated output. The governed one must be legible about its own limits.

## How to verify it

Exclude a document that matches a query and assert the response names the withholding
without disclosing the content.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it
- [PAIN-04](../pains/PAIN-04.md) Support is not industrialised and the knowledge is scattered

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
