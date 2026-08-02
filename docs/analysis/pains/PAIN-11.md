# PAIN-11 The contract lifecycle has no traceable history

Contract updates are manual, versions and approvals are not kept exhaustively, terms of
sale and use are not harmonised, and there is no clause bank.

## What it costs

Legal cannot show what was agreed, when, or on whose approval. Every negotiation
restarts from a document someone found.

## Evidence

**Direction-Juridique.pdf**

> La mise à jour des contrats devrait être automatisée et fiabilisée afin de réduire les erreurs manuelles

First expressed need, which states the present method.

**Direction-Juridique.pdf**

> Disposer d'une historisation exhaustive des versions et des validations est jugé crucial

Second: version history does not exist today.

**Direction-Juridique.pdf**

> La construction d'un clausier type robuste

Third: no clause bank exists.

**Direction-Juridique.pdf**

> La mise en place d'un outil de gestion documentaire contractuelle avec une traçabilité fine est essentielle

Fourth: no contract document management with fine traceability.

## Disposition

Directly addressed in part. Versioned, provenanced, searchable documents with an
immutable access log are most of what is asked for here.

## Requirements derived from this pain

- [REQ-03](../requirements/REQ-03.md) Let an administrator withhold any single document
- [REQ-13](../requirements/REQ-13.md) Make every answer cite its source
- [REQ-17](../requirements/REQ-17.md) Derive lineage from the data

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
