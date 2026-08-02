# PAIN-03 Spreadsheets outside the systems, and no single reference

Excel carries commercial pipelines, training follow up and Aqua forecasts, outside the
CRM.

## What it costs

Two people asking the same question get two answers, and neither can show why. This is
the specific reason an assistant reading only the systems of record would still miss the
working truth.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> Excel hors CRM partout : pipelines commerciaux, suivi formation, prévisions Aqua. Aucun référentiel unique.

Third transversal irritant, with the three named instances.

**Le-responsable-administratif-et-financier.pdf**

> les datasets non certifiés, issus par exemple d'analyses ad-hoc, ne devraient pas être utilisés pour la communication officielle

Finance proposes certified measures precisely because uncertified ones are in circulation.

## Disposition

Directly addressed. A corpus that ingests the spreadsheets and records their provenance
is the counter measure.

## Requirements derived from this pain

- [REQ-10](../requirements/REQ-10.md) Publish a catalogue that says what the data means
- [REQ-11](../requirements/REQ-11.md) Map business vocabulary to storage
- [REQ-12](../requirements/REQ-12.md) Keep the metadata taxonomy controlled
- [REQ-16](../requirements/REQ-16.md) Connect to systems on a schedule, and declare freshness

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
