# REQ-11 Map business vocabulary to storage

## Requirement

A question posed in the business's own words resolves to the tables and joins that
answer it, rather than to whichever table was mentioned.

## Why

PFG's vocabulary is French, specific and inconsistent across directorates. Without a
mapping, answers depend on which table the assistant happened to look at first.

## Evidence

**Le-responsable-administratif-et-financier.pdf**

> Ces indicateurs clés de performance (KPI) devraient être validés pour garantir une interprétation uniforme et fiable à travers toutes les entités du groupe

Uniform interpretation across entities is exactly what a semantic layer provides.

**Direction-Les-Mills-Italy-and-Planet-Formation.pdf**

> un glossaire officiel Les Mills Italy est maintenu et régulièrement mis à jour

The corpus already contains the idea of a maintained controlled vocabulary, for translation.

## How to verify it

Pose a question in business terms and assert the resolved query touches the views the
catalogue says are relevant.

## Status

In scope, partly built. Schema profiling, grain and relationship derivation run; entity
and metric derivation do not, because no extraction backend is bound.

## Pains this answers

- [PAIN-03](../pains/PAIN-03.md) Spreadsheets outside the systems, and no single reference
- [PAIN-04](../pains/PAIN-04.md) Support is not industrialised and the knowledge is scattered
- [PAIN-06](../pains/PAIN-06.md) Product and pricing reference data is heterogeneous

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
