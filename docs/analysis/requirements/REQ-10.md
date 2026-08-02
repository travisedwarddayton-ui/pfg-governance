# REQ-10 Publish a catalogue that says what the data means

## Requirement

The assistant can retrieve, without guessing, a description of every queryable view in
business language.

## Why

An assistant that does not know what a table means will write a query that runs and
answers the wrong question. The catalogue is what prevents a confident wrong answer.

## Evidence

**Le-responsable-administratif-et-financier.pdf**

> Chaque dataset devrait avoir un propriétaire identifié

Finance asks for ownership per dataset, which is a catalogue property.

**Le-responsable-administratif-et-financier.pdf**

> Un jeu restreint de mesures certifiées devrait être défini

And for a restricted set of certified measures, which is the same idea for metrics.

## How to verify it

Assert the catalogue lists every exposed view and that each has a description.

## Status

In scope, built.

## Pains this answers

- [PAIN-03](../pains/PAIN-03.md) Spreadsheets outside the systems, and no single reference
- [PAIN-04](../pains/PAIN-04.md) Support is not industrialised and the knowledge is scattered

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
