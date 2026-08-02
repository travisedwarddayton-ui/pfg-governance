# REQ-04 Log every read to a tamper evident journal

## Requirement

Every call against the corpus appends to a hash chained log whose integrity can be
recomputed from its own contents.

## Why

Annexe 3 requires journalisation. A log that can be edited without trace is a record of
what someone was willing to admit.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> chiffrement en transit et au repos, contrôle d'accès nominatif, gestion des identifiants, sauvegardes régulières, cloisonnement, journalisation

The full list of technical and organisational measures required by the DPA at Annexe 3.

**Jobifit-Planet-Fitness-Formation.pdf**

> Audit trail complet des interactions IA

Training's own target architecture asks for a complete audit trail of AI interactions.

## How to verify it

Recompute the chain from the stored rows and assert no fork and no break.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it
- [PAIN-10](../pains/PAIN-10.md) Regulatory proof is assembled by hand

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
