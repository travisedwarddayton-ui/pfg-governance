# PAIN-05 Artificial intelligence is already in use and no one governs it

Staff across at least six functions use public assistants on their own accounts, with no
written rules on what may be pasted into them.

## What it costs

Confidential and personal data leaves the perimeter with no record that it did. Under
the DPA at Annexe 3 the client is the controller, so the exposure is the client's, and
today nobody could state what was exposed.

## Evidence

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**

> ChatGPT individuels, prompts non partagés, données potentiellement sensibles vers IA publiques. Risque RGPD.

Fifth transversal irritant, and the one this product exists to answer.

**IT_PFG_Synthese_2.pdf**

> L'adoption de l'IA repose aujourd'hui sur des initiatives spontanées de Key Users.

IT confirms the pattern from the inside and lists the tools by department.

**Departement-Communication-et-Acquisition.pdf**

> s'effectuent sans règles écrites concernant les droits, le RGPD, la brand safety et les processus de validation

Acquisition states plainly that no written rule exists.

**Jobifit-Planet-Fitness-Formation.pdf**

> sans une distinction précise des données partageables

Training names the missing distinction, and calls the result a breach of both RGPD and Qualiopi.

**Jobifit-Planet-Fitness-Formation.pdf**

> constituerait une brèche RGPD et Qualiopi considérable

The consequence, in the corpus's own words.

## Disposition

This is the pain the product is built for. Note the shape carefully: the exposure runs
through browsers and personal accounts, so a governed server reduces the reason to
paste, it does not physically prevent pasting.

## Requirements derived from this pain

- [REQ-01](../requirements/REQ-01.md) Classify every document before it can be read
- [REQ-02](../requirements/REQ-02.md) Decide access with a policy engine, never with the assistant
- [REQ-03](../requirements/REQ-03.md) Let an administrator withhold any single document
- [REQ-04](../requirements/REQ-04.md) Log every read to a tamper evident journal
- [REQ-05](../requirements/REQ-05.md) Record who, not only what
- [REQ-06](../requirements/REQ-06.md) Partition by entity and brand
- [REQ-07](../requirements/REQ-07.md) Erase on request, and prove it
- [REQ-08](../requirements/REQ-08.md) Answer the breach question in minutes
- [REQ-09](../requirements/REQ-09.md) Host in Europe and remain portable
- [REQ-14](../requirements/REQ-14.md) Say what was withheld
- [REQ-20](../requirements/REQ-20.md) Authenticate the console

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
