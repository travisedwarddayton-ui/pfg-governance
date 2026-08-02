# PAIN-18 IT capacity is the binding constraint

A small team carries the estate, the projects and a growing maintenance load at the same
time.

## What it costs

Maintenance absorbs the capacity that new projects need. The audit says so explicitly:
unmanaged, it erodes the ability to deliver anything new.

## Evidence

**Direction-des-Systemes-dInformation.pdf**

> cette mission est exécutée avec un budget IT contraint et une équipe resserrée

The information systems audit on its own resourcing.

**IT_PFG_Synthese_2.pdf**

> le maintien en condition opérationnelle du SI absorbe une charge croissante qui doit être pilotée et dimensionnée, sous peine d'éroder la capacité à délivrer de nouveaux projets

IT states the mechanism itself.

**Direction-des-Systemes-dInformation.pdf**

> la recommandation consiste à ce que la DSI maximise l'effet de levier des briques standard, plutôt que de multiplier les développements spécifiques difficiles à maintenir dans la durée

And draws the design conclusion: prefer standard components over bespoke code.

## Disposition

This is a constraint on every requirement, not a problem to be solved. It is the reason
REQ-18 exists.

## Requirements derived from this pain

- [REQ-18](../requirements/REQ-18.md) Run within the capacity of the team that will own it

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
