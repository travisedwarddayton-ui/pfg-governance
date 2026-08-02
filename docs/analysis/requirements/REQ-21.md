# REQ-21 Work in French first

## Requirement

Classification, extraction, search and answers work in French to the standard expected
in English, and the interface language does not degrade the result.

## Why

Twenty of twenty one documents in the corpus are French. An English first product would
be a demonstration, not a tool.

## Evidence

**Direction-Les-Mills-Italy-and-Planet-Formation.pdf**

> Mémoires de traduction

The corpus treats language handling as an engineering concern with quality gates, not an afterthought.

**Direction-Les-Mills-Italy-and-Planet-Formation.pdf**

> un glossaire officiel Les Mills Italy est maintenu et régulièrement mis à jour

And maintains controlled French and Italian terminology deliberately.

## How to verify it

Assert classification and search quality on French documents matches the English
baseline on a held out set.

## Status

In scope, partly built. Classification runs on French; entity extraction has no backend
bound at all, in any language.

## Pains this answers

- [PAIN-04](../pains/PAIN-04.md) Support is not industrialised and the knowledge is scattered
- [PAIN-13](../pains/PAIN-13.md) Coordination is synchronous and the tools are not joined up

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
