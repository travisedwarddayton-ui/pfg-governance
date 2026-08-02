# REQ-08 Answer the breach question in minutes

## Requirement

For any window of time the system can state which documents were read, by whom, and
which were refused.

## Why

The DPA gives 72 hours to notify. Most of that budget is spent establishing what
happened, and a system that cannot answer quickly spends it all.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> Notifier au Client toute violation de données dans un délai de soixante-douze (72) heures

The obligation and its clock, from Annexe 3.

## How to verify it

Query the journal for a window and assert reads, refusals and actors are all
recoverable.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
