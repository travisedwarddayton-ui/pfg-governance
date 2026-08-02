# REQ-03 Let an administrator withhold any single document

## Requirement

An administrator can exclude one named document from assistant access without deleting
it, and the exclusion, its author and its reason are recorded.

## Why

Policy handles categories. Judgement handles the single document that policy would allow
and a human would not. Without this, the only tool for a one off is deletion, which
destroys evidence.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> contrôle d'accès nominatif

Annexe 3 requires named access control, which presumes access is something that can be granted and withdrawn.

**Direction-Juridique.pdf**

> la sécurisation des accès et le contrôle de la conformité réglementaire

Legal asks for exactly this control over contractual documents.

## How to verify it

Exclude a document, then attempt to read it through every tool and assert refusal on
each.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it
- [PAIN-11](../pains/PAIN-11.md) The contract lifecycle has no traceable history

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
