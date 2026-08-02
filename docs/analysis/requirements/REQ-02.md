# REQ-02 Decide access with a policy engine, never with the assistant

## Requirement

The decision to allow, hold, deny or redact is taken by a deterministic engine over
recorded classifications. The assistant is told the outcome and cannot influence it.

## Why

A model asked to police itself will be talked out of it. Separating the decision from
the thing being decided about is the whole mechanism.

## Evidence

**Jobifit-Planet-Fitness-Formation.pdf**

> sans validation systématique des sorties

Training names the absence of systematic validation as part of the ungoverned risk.

**Direction-des-Systemes-dInformation.pdf**

> l'importance fondamentale de la validation humaine à chaque étape clé

The information systems audit puts human validation at the centre of responsible use.

## How to verify it

Attempt a read of a denied document through every tool and assert refusal on each path.

## Status

In scope, built.

## Pains this answers

- [PAIN-05](../pains/PAIN-05.md) Artificial intelligence is already in use and no one governs it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
