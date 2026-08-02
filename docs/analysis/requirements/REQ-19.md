# REQ-19 Deliver something running, and measure it against a baseline

## Requirement

The engagement ends with software in production whose effect is measured against a
before state, not with a recommendation.

## Why

PAIN-19 says two audits already produced documents. The contract makes production the
deliverable, and the corpus records the promise explicitly.

## Evidence

**Bartholdi_PFG_Programme_90jv6.pptx**

> Pas de POC qui dort dans un répertoire.

The commitment, in the programme's own words.

**Bartholdi_PFG_Programme_90jv6.pptx**

> Baseline + gain réel

Measurement against a baseline is a named phase, days 70 to 85.

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> A/B testing de la solution et mesure du gain en environnement réel.

And the same obligation in the signed contract, phase 3.

## How to verify it

Assert a baseline was captured before deployment and that the same measure is recomputed
after.

## Status

In scope, not built. No baseline has been captured.

## Pains this answers

- [PAIN-19](../pains/PAIN-19.md) Two prior audits produced documents and no change

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
