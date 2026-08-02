# PAIN-10 Regulatory proof is assembled by hand

Qualiopi, DREETS and OPCO evidence, plus the coming e-invoicing regime, are satisfied by
people collecting documents into folders.

## What it costs

Certification and tax compliance rest on an activity that is invisible until it fails,
and the failure mode is loss of certification.

## Evidence

**Jobifit-Planet-Fitness-Formation.pdf**

> réduire drastiquement le temps passé sur les tâches administratives récurrentes

The stated objective, which describes the present burden.

**Jobifit-Planet-Fitness-Formation.pdf**

> sécuriser la conformité réglementaire

Naming Qualiopi and the OPCO requirements as what is being secured.

**Direction-Les-Mills-Italy-and-Planet-Formation.pdf**

> La génération automatique des preuves de conformité Qualiopi est observée.

The Planet Formation target architecture, which concedes generation is manual today.

**Le-responsable-administratif-et-financier.pdf**

> Un connecteur de type PDP (Plateforme de Dématérialisation Partenaire) / OD (Opérateur de Dématérialisation) compatible avec le Portail Public de Facturation (PPF) doit être étudié et déployé

E-invoicing is a dated legal obligation, not a preference.

## Disposition

Partly addressed. Retention, provenance and an immutable log are what an evidence pack
is made of.

## Requirements derived from this pain

- [REQ-04](../requirements/REQ-04.md) Log every read to a tamper evident journal
- [REQ-05](../requirements/REQ-05.md) Record who, not only what
- [REQ-07](../requirements/REQ-07.md) Erase on request, and prove it
- [REQ-13](../requirements/REQ-13.md) Make every answer cite its source
- [REQ-17](../requirements/REQ-17.md) Derive lineage from the data

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
