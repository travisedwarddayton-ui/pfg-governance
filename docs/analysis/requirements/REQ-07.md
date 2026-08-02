# REQ-07 Erase on request, and prove it

## Requirement

A document can be destroyed on request, and the destruction produces a certificate that
survives the document.

## Why

Data subject rights require erasure. Erasure with no record cannot be demonstrated to a
regulator, and the group publishes an address for these requests.

## Evidence

**EXEMPLE DEVIS.pdf**

> rgpd@planet-fitness.com

The group publishes a data protection address on customer facing paperwork, so requests will arrive.

**EXEMPLE DEVIS.pdf**

> au référent RGPD de la Société PLANET FITNESS

And names a data protection officer, which makes the obligation concrete.

## How to verify it

Erase a document, assert the object and rows are gone and the certificate remains.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it
- [PAIN-10](../pains/PAIN-10.md) Regulatory proof is assembled by hand

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
