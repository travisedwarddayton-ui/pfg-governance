# REQ-16 Connect to systems on a schedule, and declare freshness

## Requirement

Sources are read on a stated schedule, and each source declares how fresh it is expected
to be so staleness can be reported against expectation.

## Why

Today everything arrives by hand. A corpus that cannot report its own staleness
reproduces PAIN-02 inside the tool meant to relieve it.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Les rapports remontent en J+10 à J+15.

The latency the product must not reproduce.

**IT_PFG_Synthese_2.pdf**

> Salesforce (Sales + Marketing Cloud)

Named among the key software, and one of the systems that would have to be read on a schedule.

## How to verify it

Assert each registered source declares a schedule and a freshness expectation, and that
staleness is computed against the expectation.

## Status

In scope, not built. Thirty two systems are registered; none is connected.

## Pains this answers

- [PAIN-01](../pains/PAIN-01.md) The same information is entered into several systems by hand
- [PAIN-02](../pains/PAIN-02.md) Indicators arrive ten to fifteen days late
- [PAIN-03](../pains/PAIN-03.md) Spreadsheets outside the systems, and no single reference
- [PAIN-15](../pains/PAIN-15.md) Campaign and creative work is rebuilt each time
- [PAIN-16](../pains/PAIN-16.md) Automation between production tools is fragmentary

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
