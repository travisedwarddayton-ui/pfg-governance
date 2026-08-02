# REQ-17 Derive lineage from the data

## Requirement

The record of what was transformed into what is computed from the corpus, not drawn by
hand.

## Why

A hand drawn diagram is true until the next release. Lineage that is computed cannot
drift from the pipeline it describes.

## Evidence

**Direction-Juridique.pdf**

> Des processus de journalisation rigoureux sont mis en place pour

Legal treats rigorous journalisation as a compliance control.

**Le-responsable-administratif-et-financier.pdf**

> ce qui permet une traçabilité complète et facilite grandement les audits internes et externes

Finance states why traceability matters: it is what makes an audit cheap.

## How to verify it

Assert the lineage response is computed from live counts and that node counts match
direct queries.

## Status

In scope, built.

## Pains this answers

- [PAIN-10](../pains/PAIN-10.md) Regulatory proof is assembled by hand
- [PAIN-11](../pains/PAIN-11.md) The contract lifecycle has no traceable history

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
