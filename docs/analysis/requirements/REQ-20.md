# REQ-20 Authenticate the console

## Requirement

A person reaching the administration console identifies themselves before they can
change a policy or withhold a document.

## Why

REQ-05 requires named actors. An open console makes the most consequential actions in
the system the least attributable ones.

## Evidence

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> contrôle d'accès nominatif

The Annexe 3 requirement applies to the administration surface, not only to the read path.

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**

> gestion des identifiants

Credential management is named in the same list of required measures.

## How to verify it

Assert an unauthenticated request cannot change a policy or an exclusion.

## Status

In scope, BUILT. Every route that changes governance state requires a named operator;
reads stay open, because the requirement is about who may ACT, and a console nobody can
read is a console nobody checks. Fails closed: an empty operator list means nobody is
authorised yet, not that the door is off its hinges. Operators are a name and a password
hash rather than an identity provider, because REQ-18 constrains this and the rest of
the app only ever sees a ledger.Actor, so swapping the module changes nothing else.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
