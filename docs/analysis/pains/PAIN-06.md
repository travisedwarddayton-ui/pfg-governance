# PAIN-06 Product and pricing reference data is heterogeneous

Obsolete products are never purged, logistics and technical attributes are missing, and
creating products in bulk is manual.

## What it costs

Quotations carry wrong dimensions and weights, stock is mismanaged, and the corpus
itself says this blocks any serious AI ambition.

## Evidence

**Direction-des-Equipements-Planet-Fitness.pdf**

> Produits obsolètes non purgés

First of three named defects in the product reference.

**Direction-des-Equipements-Planet-Fitness.pdf**

> Attributs logistiques ou techniques incomplets

Second. Dimensions, weight, technical specification and compatibility are missing.

**Direction-des-Equipements-Planet-Fitness.pdf**

> empêche toute ambition sérieuse en matière d'Intelligence Artificielle qui requiert une base de données produit propre et cohérente

The audit draws the conclusion itself: this is a precondition, not a side issue.

## Disposition

A precondition on someone else's roadmap. Worth stating because it bounds what any
assistant can honestly answer about equipment.

## Requirements derived from this pain

- [REQ-11](../requirements/REQ-11.md) Map business vocabulary to storage
- [REQ-12](../requirements/REQ-12.md) Keep the metadata taxonomy controlled

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
