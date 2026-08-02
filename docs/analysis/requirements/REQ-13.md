# REQ-13 Make every answer cite its source

## Requirement

An answer names the documents it rests on, and the reader can open them.

## Why

An uncited answer cannot be checked, and an answer that cannot be checked cannot be used
in a regulated process.

## Evidence

**Departement-Communication-et-Acquisition.pdf**

> la véracité des informations est vérifiée, et toute inexactitude est éliminée en s'appuyant sur des sources fiables et à jour

Acquisition already treats source backed verification as a required control step.

**Direction-Marketing-et-Communication.pdf**

> Chaque production passe par une validation humaine formelle et rigoureuse avant diffusion

Marketing requires human validation before publication, which requires something to validate against.

## How to verify it

Assert every tool response carries the document identifiers it drew on.

## Status

In scope, built.

## Pains this answers

- [PAIN-04](../pains/PAIN-04.md) Support is not industrialised and the knowledge is scattered
- [PAIN-10](../pains/PAIN-10.md) Regulatory proof is assembled by hand
- [PAIN-11](../pains/PAIN-11.md) The contract lifecycle has no traceable history
- [PAIN-15](../pains/PAIN-15.md) Campaign and creative work is rebuilt each time

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
