# PAIN-16 Automation between production tools is fragmentary

Wrike, Frame.io, exports, publication scheduling and statistics are joined by hand where
they are joined at all.

## What it costs

Repetitive work is done manually, error risk rises, and performance data is too costly
to consolidate to be used.

## Evidence

**Service-Audiovisuel.pdf**

> Les automatisations entre Wrike, Frame.io, les exports, la planification des publications et la remontée des statistiques restent fragmentaires.

The finding.

**Service-Audiovisuel.pdf**

> Cette absence d'intégration fluide entraîne une perte de temps significative, une augmentation des risques d'erreurs humaines

The consequence.

## Disposition

Related to PAIN-01. Kept separate because the cause is missing integration between
production tools rather than duplicate entry into systems of record.

## Requirements derived from this pain

- [REQ-16](../requirements/REQ-16.md) Connect to systems on a schedule, and declare freshness

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
