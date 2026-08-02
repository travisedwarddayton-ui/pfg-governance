# REQ-09 Host in Europe and remain portable

## Requirement

The corpus and the models that read it run on infrastructure the client can point at,
and the client can leave with its data and its configuration.

## Why

Sovereign European hosting is stated as a design property of the programme, not a
preference, and portability is named as the guard against vendor lock in.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Hébergement souverain européen by design, code source remis à PFG.

Stated as a property of the approach, together with source code handover.

**Bartholdi_PFG_Programme_90jv6.pptx**

> Principes de souveraineté et de portabilité (éviter la dépendance éditeur)

Portability named explicitly in the target architecture deliverable.

## How to verify it

Assert the deployment has no dependency that pins it to one hosting provider.

## Status

In scope, partly built. The runtime is a single container; the assistant that reads it
is a hosted service outside that boundary.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
