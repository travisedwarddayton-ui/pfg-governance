# REQ-18 Run within the capacity of the team that will own it

## Requirement

Operating the system requires no data engineer, no data scientist and no platform the
current team does not already run.

## Why

This is the lesson of PAIN-19 stated as a constraint. A correct architecture that nobody
on site can operate has the same outcome as no architecture.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> La DSI dispose de 5 personnes polyvalentes, sans data engineer ni data scientist

The staffing reality against which any proposal is judged.

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Six cas d'usage IA en six mois auraient demandé 8 à 10 ETP data, indisponibles.

The arithmetic that killed the previous plan.

**Direction-des-Systemes-dInformation.pdf**

> la recommandation consiste à ce que la DSI maximise l'effet de levier des briques standard

And the design principle the information systems audit drew from it.

## How to verify it

Count the runtime dependencies and the operational actions required per week, and assert
both are within a single container and a single administrator.

## Status

In scope, built. One container, one administrator action to connect.

## Pains this answers

- [PAIN-18](../pains/PAIN-18.md) IT capacity is the binding constraint
- [PAIN-19](../pains/PAIN-19.md) Two prior audits produced documents and no change

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
