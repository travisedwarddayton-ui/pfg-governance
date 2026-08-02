# REQ-06 Partition by entity and brand

## Requirement

A rule can restrict a document to a named brand or legal entity, and a reader outside
that partition cannot reach it.

## Why

Annexe 3 requires cloisonnement. The group runs several brands and at least one foreign
subsidiary, so the partition is real, not theoretical.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> cloisonnement

Named in the Annexe 3 list of required measures.

**IT_PFG_Synthese_2.pdf**

> Sage 100C (compta, gestion co., Acs) – Multi sociétés

The finance system is explicitly multi company, which is what makes partition necessary.

## How to verify it

Set a brand restriction, then read as another brand and assert refusal.

## Status

In scope, not built. The rule schema has no brand condition today.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
