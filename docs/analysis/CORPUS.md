# The corpus this analysis is derived from

Twenty two documents were uploaded. Twenty one are live and one was erased on
request, which is why the erasure certificate exists and the document does not.
907,311 characters of extracted text across 162 chunks.

Twenty of the twenty one are French. One is English.

## Inventory

| Document | Category | Sensitivity | Chars | What it is |
|---|---|---|---|---|
| Direction-Les-Mills-Italy-and-Planet-Formation.pdf | training | internal | 79,635 | Les Mills Italy and Planet Formation audit, two perimeters in one document. |
| EXEMPLE DEVIS.pdf | commercial | confidential | 70,604 | A customer facing equipment quotation with the general terms of sale attached. Not an audit: present as an example of the commercial paperwork. |
| Direction-des-Equipements-Planet-Fitness.pdf | supply chain | internal | 68,435 | Equipment directorate audit. |
| Direction-Planet-Aqua.pdf | training | internal | 65,760 | Planet Aqua directorate audit. |
| Direction-des-Systemes-dInformation.pdf | information_technology | internal | 64,749 | Information systems directorate audit. |
| Departement-Communication-et-Acquisition.pdf | marketing | internal | 62,353 | Communication and acquisition audit. |
| Direction-Juridique.pdf | legal | internal | 59,443 | Legal directorate audit. |
| Le-responsable-administratif-et-financier.pdf | finance | internal | 56,893 | Administrative and financial manager audit. |
| Jobifit-Planet-Fitness-Formation.pdf | training | confidential | 53,305 | Jobifit training audit. |
| Mode_le Contrat Outsourcing Pre_paye_ 1 an.pdf | legal | confidential | 49,274 | DEV-ID prepaid outsourcing contract template. |
| Direction-Marketing-et-Communication.pdf | marketing | internal | 48,178 | Marketing and communication audit. |
| Service-Audiovisuel.pdf | training | internal | 47,828 | Audiovisual service audit. |
| Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx | commercial | confidential | 45,879 | The signed engagement. Scope, fees, acceptance, confidentiality, RGPD, liability, intellectual property, and the DPA at Annexe 3. |
| Service-Finance-DAF.pdf | finance | internal | 45,434 | Group finance directorate audit. |
| Direction-Commerciale.pdf | commercial | internal | 41,321 | Commercial directorate audit. |
| Devis Letztec Plateau Agents IA.pdf | commercial | confidential | 16,761 | Dev-ID quotation for the agent build capacity behind Letztec, with day rates and two staffing scenarios. |
| IT_PFG_Synthese_2.pdf | IT | internal | 10,430 | The IT department's own account of itself: team, estate, maintenance load, project roadmap, current AI usage, and the governance it proposes. |
| Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx | strategy | confidential | 8,132 | Bartholdi executive synthesis of the twelve departmental audits, the 28 use case map, the Pareto scoring and the 90 day pilot recommendation. |
| Bartholdi_PFG_Programme_90jv6.pptx | commercial | confidential | 7,691 | The 90 day programme offered to Vanessa: four deliverables, the team, the decision gate. |
| IA_IT_Marketing_19052026.pdf | marketing | internal | 5,197 | The IT and Marketing working session on the design system, Claude assisted integration and Claude licences. |
| PROCESSUS SUPPLY CHAIN.pptx | supply chain | internal | 9 | One slide, nine characters of extractable text. Effectively empty. |

## How to reproduce any citation

Every quotation in these documents is a verbatim substring of the extracted text
of the file it is attributed to. To check one by hand:

```sql
SELECT d.filename, k.seq, k.text
FROM doc_chunks k JOIN documents d USING (doc_id)
WHERE d.filename = '<file>' AND k.text LIKE '%<fragment>%';
```

`tests/verify_analysis.py` does this for every quotation in every file under
`docs/analysis/` and fails if one does not resolve. Whitespace is normalised on
both sides before comparison, because the PDF extraction wraps mid sentence.

## Known defects in the corpus itself

These are facts about the data, found while reading it. They matter because they
bound what any assistant can honestly answer, and because two of them are
instances of the very pains the corpus describes.

**The entity layer was miscalibrated. NOW FIXED.** 414 entities were extracted
under exactly two labels, `programme` and `club`, with software filed under
`programme` and companies under `club`. Two causes, neither of them the one the
gap list assumed: only two of nine labels were ever defined to the model, and
extraction read the first four chunks, which on this corpus is 45% of the text.
Both are closed. The corpus now holds 3,975 entities across twelve types, with
person, organisation, money, role and date populated for the first time.
Cross window type conflicts sit at 3.4% of distinct values, down from 6.0%
before values were reconciled to one type each.

**The business category vocabulary was inconsistent. NOW FIXED.** The corpus
held both `information_technology` and `IT` for the same kind of document, so any
count grouped by category was wrong. Eight canonical values now, all inside the
declared vocabulary. This was the same defect the equipment audit describes in
PFG's own product reference at [PAIN-06](pains/PAIN-06.md), which is worth
admitting before we describe theirs.

**One document is empty.** `PROCESSUS SUPPLY CHAIN.pptx` yields nine characters
of extractable text from one slide. Supply chain is a named roadmap project and
a dependency of the second ranked Pareto initiative, and the corpus holds no
usable content for it.

**The Pareto deck is a partial export.** Eight slides are present; their footers
number them 5 through 12 of 20. The title says `sans reco pour l'instant`, so
the omission is deliberate on the author's part rather than an extraction fault.
The recommendation slides are not in the corpus and no claim here rests on them.

**The audit journal contains test data.** 600 of 998 journal rows are
`stress.append` entries written by a concurrency test that should never have
been pointed at the live ledger. They are not evidence of anything except that
mistake, and any statistic drawn from the journal must exclude them.

---

Derived from the corpus, not from any earlier deliverable.
