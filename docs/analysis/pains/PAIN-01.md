# PAIN-01 The same information is entered into several systems by hand

Salesforce, Sage, Excel and SharePoint each receive the same facts, typed again each
time.

## What it costs

Time, and a divergence between systems that no one reconciles. Once two systems
disagree, every downstream number inherits the disagreement and no report can be trusted
without a manual check.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Les mêmes informations sont saisies dans Salesforce, Sage, Excel, et SharePoint. Coût en temps et erreurs.

Named as the first of five transversal irritants, confirmed across all twelve audits.

**Service-Finance-DAF.pdf**

> La diminution significative des ressaisies manuelles

Finance states the reduction of manual re-entry as the mechanism behind a 30 to 40 percent processing time reduction, which concedes that re-entry is what happens today.

**Jobifit-Planet-Fitness-Formation.pdf**

> en éliminant la ressaisie manuelle

Training states the same, for examination grids.

## Disposition

Addressed in part. A governed corpus removes re-reading, not re-typing.

## Requirements derived from this pain

- [REQ-15](../requirements/REQ-15.md) Ingest transactional rows, not only documents
- [REQ-16](../requirements/REQ-16.md) Connect to systems on a schedule, and declare freshness

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
