# REQ-05 Record who, not only what

## Requirement

Each journal entry names the actor: a person, a session, or an explicitly labelled
system process.

## Why

Annexe 3 says named access control. An unauthenticated console produces entries
attributable to nobody, which cannot support a breach notification.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> contrôle d'accès nominatif

The requirement, verbatim, from Annexe 3.

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> Notifier au Client toute violation de données dans un délai de soixante-douze (72) heures

A 72 hour notification obligation is unmeetable if you cannot say whose access was involved.

## How to verify it

Assert every journal row carries an actor kind and identifier, and that the console path
is honestly labelled rather than attributed to a person.

## Status

In scope, BUILT. Console entries now name the operator. Closing this also removed three
audit calls that hardcoded the actor as the string "admin", claiming a person had acted
when the system did not know who: the invented identity this requirement exists to
prevent, sitting inside the audit trail. A refused mutation is journalled too,
attributed to the anonymous caller and naming the path attempted.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it
- [PAIN-10](../pains/PAIN-10.md) Regulatory proof is assembled by hand

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
