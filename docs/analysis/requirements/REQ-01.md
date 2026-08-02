# REQ-01 Classify every document before it can be read

## Requirement

No document is available to an assistant until its sensitivity, its business category
and whether it holds personal data have been determined and recorded.

## Why

Access rules can only discriminate on properties that exist. Classification is what
turns a pile of files into something a rule can act on.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> Le Client est responsable de traitement

The client is the controller, so the client must be able to say what categories of data it holds.

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> Les catégories de données, finalités, durées et mesures de sécurité sont détaillées à l'Annexe 3

Categories of data are a contractual artefact, not an internal convenience.

## How to verify it

Query the classification of every ready document and assert none is null.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
