# The business objective

## Stated in one sentence

PFG wants to convert the artificial intelligence its staff are already using on
their own initiative into a governed capability that measurably speeds the work
up, and it wants the proof to be something running in production rather than
another report.

## Where that comes from

Three documents state it, from three different points of view, and they agree.

**IT_PFG_Synthese_2.pdf**, the IT department describing what it needs:

> PFG souhaite aujourd'hui structurer l'adoption de l'IA

and the shape of the move:

> passer d'expérimentations isolées à une stratégie cohérente et transversale

That is the objective in the client's own words. Note what it is not. It is not
"become compliant". Compliance appears in the same document as one of four
deployment concerns, not as the goal.

**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**, the
advisor's framing after twelve departmental audits:

> Un seul cas d'usage agentique, livrable en production au jour 42.

and the governing constraint on how it is to be reached:

> aucun nouvel audit ne sera commandé

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx**, the signed
obligation, phase 3:

> A/B testing de la solution et mesure du gain en environnement réel.

## What the objective is measured by

The corpus is unusually explicit about this, which is a gift.

**Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx** fixes the commercial
frame:

> SOIXANTE MILLE EUROS HORS TAXES (60 000 € HT)

for a fixed term:

> pour une durée ferme de douze (12) semaines

against an obligation of means, not of result:

> Les Prestations relèvent d'une obligation de moyens et non d'une obligation de résultat.

That last clause matters for how any claim should be worded. The engagement is
not permitted to promise an outcome, so the honest measure is delivery and
measurement, not a guaranteed percentage.

## The four questions the client actually asked

**IT_PFG_Synthese_2.pdf** closes with an open discussion slide. These are the
questions on it, and they are the real brief:

> Quels projets peuvent accélerer grace à l'IA ?

> Quels services sont les plus mûrs pour démarrer ?

> Quels obstacles à l'adoption avez-vous identifiés ?

> Quel budget et quelle timeline envisagez-vous ?

Any deliverable that does not answer these four has not answered the client.

## Why governance is a means here and not the end

This distinction decides how the product should be described, so it is worth
being exact about it.

Governance appears in the corpus in three places. As one of four deployment
principles in the IT synthesis, alongside progressivity and inclusion. As the
fifth of five transversal irritants in the Pareto. And as a contractual
obligation in Annexe 3. In none of those is it presented as the thing PFG is
trying to achieve.

What PFG is trying to achieve is stated in
**Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx** as the
reason for choosing a pilot at all:

> Réplicable sur 2 500 clubs et 48 pays par changement de langue

Governance is what makes that legal and repeatable. It is a necessary property
of the answer, not the question.

## Why the manner of delivery is part of the objective

The same document records how the two previous attempts landed:

> Deux audits successifs ont produit des documents sérieux mais aucune action.

and why the second one could not be executed:

> stack pour ETI de 500 personnes, alors que la DSI compte 5 personnes polyvalentes

and the response adopted, attributed to Christophe Andanson on 31 March 2026:

> Refaire un audit, ça n'a pas bien de sens. Allons à la pratique.

**Bartholdi_PFG_Programme_90jv6.pptx** names the earlier work being superseded:

> Synthèse des audits Vincent Martin et audit interne

A third document that recommends rather than delivers will be read as the same
pattern repeating. See [PAIN-19](pains/PAIN-19.md).

## The constraint that shapes every answer

From **Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx**:

> La DSI dispose de 5 personnes polyvalentes, sans data engineer ni data scientist

Everything proposed is judged against that sentence. See
[PAIN-18](pains/PAIN-18.md) and [REQ-18](requirements/REQ-18.md).

Note one discrepancy worth carrying forward rather than resolving here.
**IT_PFG_Synthese_2.pdf** names nine people on the IT team, and
**Direction-des-Systemes-dInformation.pdf** describes four roles:

> Deux administrateurs Salesforce

The figure of five is the advisor's, the fuller list is IT's own. Whichever is
right, none of the three accounts contains a data engineer or a data scientist,
which is the part the constraint actually turns on.

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
