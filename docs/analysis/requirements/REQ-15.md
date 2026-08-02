# REQ-15 Ingest transactional rows, not only documents

## Requirement

Rows with a schema and a grain are ingested as rows, keeping their types and their key,
alongside documents that are chunked.

## Why

The two highest scoring initiatives in the Pareto are transactional. A corpus that only
holds documents cannot serve them, which bounds the product's reach regardless of how
well it handles documents.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Réception, OCR via AI Builder, import Sage avec circuits d'approbation.

The second ranked initiative is an invoice pipeline into the accounting system.

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Scoring prédictif clubs prospects, enrichissement B2B

The first ranked initiative is predictive scoring over CRM records.

## How to verify it

Ingest a table and assert its rows keep their types and their key.

## Status

In scope, not built. Every row in the corpus today is a document.

## Pains this answers

- [PAIN-01](../pains/PAIN-01.md) The same information is entered into several systems by hand
- [PAIN-02](../pains/PAIN-02.md) Indicators arrive ten to fifteen days late
- [PAIN-12](../pains/PAIN-12.md) Digital acquisition cannot be joined to the pipeline

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
