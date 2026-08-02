# REQ-12 Keep the metadata taxonomy controlled

## Requirement

Classification values come from a declared, versioned vocabulary, and a value outside it
is rejected rather than stored.

## Why

The corpus already carries the defect this prevents. Two spellings of the same category
exist today, which means any count grouped by category is wrong.

## Evidence

**Direction-des-Equipements-Planet-Fitness.pdf**

> Le référentiel produits de l'organisation apparaît hétérogène

The same failure, in the business's own reference data, with consequences the audit itemises.

**Le-responsable-administratif-et-financier.pdf**

> afin d'éviter toute disparité ou confusion et d'assurer une cohérence dans les informations partagées

Finance states the purpose of a controlled vocabulary directly.

## How to verify it

Group documents by business category and assert no two values differ only by spelling or
case.

## Status

In scope, not built. The live corpus holds both information_technology and IT.

## Pains this answers

- [PAIN-03](../pains/PAIN-03.md) Spreadsheets outside the systems, and no single reference
- [PAIN-06](../pains/PAIN-06.md) Product and pricing reference data is heterogeneous

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
