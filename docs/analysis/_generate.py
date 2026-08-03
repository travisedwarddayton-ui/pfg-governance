#!/usr/bin/env python3
"""Generate the PFG pain, requirement and objective analysis from one source of truth.

Why generated rather than hand written: the traceability matrix, the coverage
counts and the cross references in forty odd files have to agree with each other.
Maintained by hand they drift on the first edit, and a requirements set whose
matrix disagrees with its own documents is worse than no matrix.

Every claim carries a verbatim quotation from the corpus. tests/verify_analysis.py
re-reads those quotations out of the database and fails if one of them is not
there, so a citation cannot rot into a paraphrase.

Run:  python3 docs/analysis/_generate.py
"""
import os
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))

# --------------------------------------------------------------------------
# THE CORPUS THIS IS DERIVED FROM
# --------------------------------------------------------------------------
CORPUS = [
    ("Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx",
     "Bartholdi executive synthesis of the twelve departmental audits, the 28 use "
     "case map, the Pareto scoring and the 90 day pilot recommendation.",
     "strategy", "confidential", 8132),
    ("Bartholdi_PFG_Programme_90jv6.pptx",
     "The 90 day programme offered to Vanessa: four deliverables, the team, the "
     "decision gate.", "commercial", "confidential", 7691),
    ("Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx",
     "The signed engagement. Scope, fees, acceptance, confidentiality, RGPD, "
     "liability, intellectual property, and the DPA at Annexe 3.",
     "commercial", "confidential", 45879),
    ("Devis Letztec Plateau Agents IA.pdf",
     "Dev-ID quotation for the agent build capacity behind Letztec, with day rates "
     "and two staffing scenarios.", "commercial", "confidential", 16761),
    ("IT_PFG_Synthese_2.pdf",
     "The IT department's own account of itself: team, estate, maintenance load, "
     "project roadmap, current AI usage, and the governance it proposes.",
     "IT", "internal", 10430),
    ("IA_IT_Marketing_19052026.pdf",
     "The IT and Marketing working session on the design system, Claude assisted "
     "integration and Claude licences.", "marketing", "internal", 5197),
    ("Direction-Commerciale.pdf", "Commercial directorate audit.", "commercial", "internal", 41321),
    ("Direction-des-Systemes-dInformation.pdf", "Information systems directorate audit.",
     "information_technology", "internal", 64749),
    ("Service-Finance-DAF.pdf", "Group finance directorate audit.", "finance", "internal", 45434),
    ("Le-responsable-administratif-et-financier.pdf",
     "Administrative and financial manager audit.", "finance", "internal", 56893),
    ("Direction-Juridique.pdf", "Legal directorate audit.", "legal", "internal", 59443),
    ("Direction-Marketing-et-Communication.pdf", "Marketing and communication audit.",
     "marketing", "internal", 48178),
    ("Departement-Communication-et-Acquisition.pdf", "Communication and acquisition audit.",
     "marketing", "internal", 62353),
    ("Service-Audiovisuel.pdf", "Audiovisual service audit.", "training", "internal", 47828),
    ("Direction-des-Equipements-Planet-Fitness.pdf", "Equipment directorate audit.",
     "supply chain", "internal", 68435),
    ("Jobifit-Planet-Fitness-Formation.pdf", "Jobifit training audit.", "training", "confidential", 53305),
    ("Direction-Les-Mills-Italy-and-Planet-Formation.pdf",
     "Les Mills Italy and Planet Formation audit, two perimeters in one document.",
     "training", "internal", 79635),
    ("Direction-Planet-Aqua.pdf", "Planet Aqua directorate audit.", "training", "internal", 65760),
    ("EXEMPLE DEVIS.pdf",
     "A customer facing equipment quotation with the general terms of sale attached. "
     "Not an audit: present as an example of the commercial paperwork.",
     "commercial", "confidential", 70604),
    ("Mode_le Contrat Outsourcing Pre_paye_ 1 an.pdf",
     "DEV-ID prepaid outsourcing contract template.", "legal", "confidential", 49274),
    ("PROCESSUS SUPPLY CHAIN.pptx",
     "One slide, nine characters of extractable text. Effectively empty.",
     "supply chain", "internal", 9),
]

# --------------------------------------------------------------------------
# PAINS.  (id, title, one line, [ (source_file, verbatim_quote, gloss) ], notes)
# --------------------------------------------------------------------------
P = []


def pain(pid, title, summary, cost, evidence, disposition):
    """disposition: what this project does about the pain, including "nothing"."""
    assert disposition.strip(), f"{pid} has no disposition"
    P.append(dict(id=pid, title=title, summary=summary, cost=cost,
                  evidence=evidence, disposition=disposition))


PARETO = "Audit Pareto Simplifie pour Vanessa (sans reco pour l'instant).pptx"
ITSYN = "IT_PFG_Synthese_2.pdf"
LMI = "Direction-Les-Mills-Italy-and-Planet-Formation.pdf"
EQUIP = "Direction-des-Equipements-Planet-Fitness.pdf"
JURI = "Direction-Juridique.pdf"
COMM = "Direction-Commerciale.pdf"
MKTG = "Direction-Marketing-et-Communication.pdf"
ACQ = "Departement-Communication-et-Acquisition.pdf"
AV = "Service-Audiovisuel.pdf"
DAF = "Service-Finance-DAF.pdf"
RAF = "Le-responsable-administratif-et-financier.pdf"
JOBIFIT = "Jobifit-Planet-Fitness-Formation.pdf"
DSI = "Direction-des-Systemes-dInformation.pdf"
CONTRAT = "Contrat-Planet-Fitness-V3-Letztec-Bartholdi Labs.docx"

pain("PAIN-01", "The same information is entered into several systems by hand",
     "Salesforce, Sage, Excel and SharePoint each receive the same facts, typed "
     "again each time.",
     "Time, and a divergence between systems that no one reconciles. Once two "
     "systems disagree, every downstream number inherits the disagreement and no "
     "report can be trusted without a manual check.",
     [(PARETO,
       "Les mêmes informations sont saisies dans Salesforce, Sage, Excel, et SharePoint. Coût en temps et erreurs.",
       "Named as the first of five transversal irritants, confirmed across all twelve audits."),
      (DAF,
       "La diminution significative des ressaisies manuelles",
       "Finance states the reduction of manual re-entry as the mechanism behind a 30 to 40 percent "
       "processing time reduction, which concedes that re-entry is what happens today."),
      (JOBIFIT,
       "en éliminant la ressaisie manuelle",
       "Training states the same, for examination grids.")],
     "Addressed in part. A governed corpus removes re-reading, not re-typing.")

pain("PAIN-02", "Indicators arrive ten to fifteen days late",
     "Reporting lands at J+10 to J+15, which is after the period it describes can "
     "be influenced.",
     "No tactical decision can be steered on current data. Management reacts to a "
     "picture of the past and calls it steering.",
     [(PARETO,
       "Les rapports remontent en J+10 à J+15. Aucune décision tactique pilotable en temps réel.",
       "Second of the five transversal irritants."),
      (RAF,
       "Le processus de clôture financière mensuelle est structuré pour s'achever dans un délai de J+3 à J+5",
       "The finance target is J+3 to J+5, which sets the distance still to travel.")],
     "Out of scope for a document corpus. Named because any freshness claim the "
     "product makes will be read against this number.")

pain("PAIN-03", "Spreadsheets outside the systems, and no single reference",
     "Excel carries commercial pipelines, training follow up and Aqua forecasts, "
     "outside the CRM.",
     "Two people asking the same question get two answers, and neither can show "
     "why. This is the specific reason an assistant reading only the systems of "
     "record would still miss the working truth.",
     [(PARETO,
       "Excel hors CRM partout : pipelines commerciaux, suivi formation, prévisions Aqua. Aucun référentiel unique.",
       "Third transversal irritant, with the three named instances."),
      (RAF,
       "les datasets non certifiés, issus par exemple d'analyses ad-hoc, ne devraient pas être utilisés pour la communication officielle",
       "Finance proposes certified measures precisely because uncertified ones are in circulation.")],
     "Directly addressed. A corpus that ingests the spreadsheets and records their "
     "provenance is the counter measure.")

pain("PAIN-04", "Support is not industrialised and the knowledge is scattered",
     "Club and instructor requests arrive through whatever channel the requester "
     "chose, with no queue, no service level and no shared answer.",
     "Answer quality depends on who happens to pick the request up. The same "
     "question is researched from scratch repeatedly, and contradictory answers "
     "reach partners.",
     [(PARETO,
       "Service après vente non structuré (Direction Equipements), service B2B et B2I non industrialisé (Les Mills Italy).",
       "Fourth transversal irritant, naming the two worst instances."),
      (LMI,
       "un manque de processus clairs, d'une file d'attente pour gérer les requêtes, de niveaux de service (SLA) définis, d'une base de connaissances centralisée pour des réponses cohérentes",
       "The Les Mills Italy audit itemises exactly what is absent."),
      (LMI,
       "cette approche ad hoc entraîne des délais de réponse variables, des informations contradictoires et une absence de suivi",
       "And the consequence it produces.")],
     "Directly addressed. A governed corpus is the shared answer this describes "
     "the absence of.")

pain("PAIN-05", "Artificial intelligence is already in use and no one governs it",
     "Staff across at least six functions use public assistants on their own "
     "accounts, with no written rules on what may be pasted into them.",
     "Confidential and personal data leaves the perimeter with no record that it "
     "did. Under the DPA at Annexe 3 the client is the controller, so the exposure "
     "is the client's, and today nobody could state what was exposed.",
     [(PARETO,
       "ChatGPT individuels, prompts non partagés, données potentiellement sensibles vers IA publiques. Risque RGPD.",
       "Fifth transversal irritant, and the one this product exists to answer."),
      (ITSYN,
       "L'adoption de l'IA repose aujourd'hui sur des initiatives spontanées de Key Users.",
       "IT confirms the pattern from the inside and lists the tools by department."),
      (ACQ,
       "s'effectuent sans règles écrites concernant les droits, le RGPD, la brand safety et les processus de validation",
       "Acquisition states plainly that no written rule exists."),
      (JOBIFIT,
       "sans une distinction précise des données partageables",
       "Training names the missing distinction, and calls the result a breach of both RGPD and Qualiopi."),
      (JOBIFIT,
       "constituerait une brèche RGPD et Qualiopi considérable",
       "The consequence, in the corpus's own words.")],
     "This is the pain the product is built for. Note the shape carefully: the "
     "exposure runs through browsers and personal accounts, so a governed server "
     "reduces the reason to paste, it does not physically prevent pasting.")

pain("PAIN-06", "Product and pricing reference data is heterogeneous",
     "Obsolete products are never purged, logistics and technical attributes are "
     "missing, and creating products in bulk is manual.",
     "Quotations carry wrong dimensions and weights, stock is mismanaged, and the "
     "corpus itself says this blocks any serious AI ambition.",
     [(EQUIP,
       "Produits obsolètes non purgés",
       "First of three named defects in the product reference."),
      (EQUIP,
       "Attributs logistiques ou techniques incomplets",
       "Second. Dimensions, weight, technical specification and compatibility are missing."),
      (EQUIP,
       "empêche toute ambition sérieuse en matière d'Intelligence Artificielle qui requiert une base de données produit propre et cohérente",
       "The audit draws the conclusion itself: this is a precondition, not a side issue.")],
     "A precondition on someone else's roadmap. Worth stating because it bounds "
     "what any assistant can honestly answer about equipment.")

pain("PAIN-07", "Quoting and site layout depend on individual expertise",
     "Cost rules for carriage and installation are barely standardised, so each "
     "quotation is rebuilt by hand from someone's memory.",
     "The audit names three consequences: a longer quote to order cycle, margin "
     "eroded by arithmetic and omission, and new commercial hires who cannot become "
     "productive quickly.",
     [(EQUIP,
       "La construction des devis et des implantations repose fortement sur l'expertise humaine, avec une standardisation limitée des règles de coûts port/installation.",
       "The statement of the dependency."),
      (EQUIP,
       "Les erreurs humaines lors des calculs manuels, l'oubli de certains postes de coûts ou une évaluation subjective des risques peuvent directement impacter la rentabilité des projets",
       "The margin consequence, in the audit's own terms."),
      (EQUIP,
       "Les nouvelles recrues commerciales peinent à maîtriser rapidement la complexité des règles tarifaires",
       "The onboarding consequence.")],
     "Not addressed by this product. A corpus can surface past quotations as "
     "precedent, which is useful and is not the same as a pricing engine.")

pain("PAIN-08", "Planning is done by hand on combinatorial problems",
     "Sales rounds are built by hand in Google Maps, and training sessions are "
     "scheduled against trainer, room, equipment and catchment constraints manually.",
     "Time spent on arrangement rather than on selling or teaching, and routes and "
     "timetables that are feasible rather than good.",
     [(COMM,
       "dans une logique encore très manuelle",
       "On the use of Google Maps for regional rounds."),
      (COMM,
       "Construction \"à la main\" des itinéraires, nécessitant un temps considérable de planification et de réajustement.",
       "The audit's description of the current method."),
      (LMI,
       "une réduction estimée à 70% du temps de planification manuelle est anticipée",
       "The training side quantifies the prize, which implies the present cost.")],
     "Not addressed by this product. Named so the roadmap does not silently drop it.")

pain("PAIN-09", "Cancellations and unpaid invoices are handled after the fact",
     "Action begins when a club announces departure, stops paying, or the file "
     "reaches a lawyer.",
     "Retention opportunities are gone by the time anyone acts, and recovery costs "
     "more than prevention would have.",
     [(LMI,
       "le suivi des résiliations et des impayés est majoritairement réactif",
       "The statement of the pattern."),
      (LMI,
       "l'organisation ne dispose pas d'outils efficaces pour détecter les signaux faibles",
       "And the reason: no weak signal detection over engagement, complaints or training attendance.")],
     "Not addressed directly. The weak signals named are transactional, which is "
     "the boundary described in PAIN-18 and REQ-15.")

pain("PAIN-10", "Regulatory proof is assembled by hand",
     "Qualiopi, DREETS and OPCO evidence, plus the coming e-invoicing regime, are "
     "satisfied by people collecting documents into folders.",
     "Certification and tax compliance rest on an activity that is invisible until "
     "it fails, and the failure mode is loss of certification.",
     [(JOBIFIT,
       "réduire drastiquement le temps passé sur les tâches administratives récurrentes",
       "The stated objective, which describes the present burden."),
      (JOBIFIT,
       "sécuriser la conformité réglementaire",
       "Naming Qualiopi and the OPCO requirements as what is being secured."),
      (LMI,
       "La génération automatique des preuves de conformité Qualiopi est observée.",
       "The Planet Formation target architecture, which concedes generation is manual today."),
      (RAF,
       "Un connecteur de type PDP (Plateforme de Dématérialisation Partenaire) / OD (Opérateur de Dématérialisation) compatible avec le Portail Public de Facturation (PPF) doit être étudié et déployé",
       "E-invoicing is a dated legal obligation, not a preference.")],
     "Partly addressed. Retention, provenance and an immutable log are what an "
     "evidence pack is made of.")

pain("PAIN-11", "The contract lifecycle has no traceable history",
     "Contract updates are manual, versions and approvals are not kept "
     "exhaustively, terms of sale and use are not harmonised, and there is no "
     "clause bank.",
     "Legal cannot show what was agreed, when, or on whose approval. Every "
     "negotiation restarts from a document someone found.",
     [(JURI,
       "La mise à jour des contrats devrait être automatisée et fiabilisée afin de réduire les erreurs manuelles",
       "First expressed need, which states the present method."),
      (JURI,
       "Disposer d'une historisation exhaustive des versions et des validations est jugé crucial",
       "Second: version history does not exist today."),
      (JURI,
       "La construction d'un clausier type robuste",
       "Third: no clause bank exists."),
      (JURI,
       "La mise en place d'un outil de gestion documentaire contractuelle avec une traçabilité fine est essentielle",
       "Fourth: no contract document management with fine traceability.")],
     "Directly addressed in part. Versioned, provenanced, searchable documents "
     "with an immutable access log are most of what is asked for here.")

pain("PAIN-12", "Digital acquisition cannot be joined to the pipeline",
     "Search, advertising and email generate traffic that cannot be traced through "
     "to opportunities and orders, and tracking discipline is inconsistent.",
     "Marketing spend is not steered on return, because return cannot be measured. "
     "The audit notes marketing is not held to the same rigour as the profit and "
     "loss.",
     [(EQUIP,
       "L'acquisition digitale (SEO, SEA, emailing) est difficile à relier proprement au pipeline réel.",
       "The statement of the disconnection."),
      (EQUIP,
       "le marketing ne bénéficie pas encore de la même rigueur de pilotage que le P&L",
       "The consequence, stated as a comparison the business will recognise."),
      (ACQ,
       "La discipline de tracking (UTM, nomenclatures, tests d'incrémentalité) est inconsistante",
       "The upstream cause, from the acquisition audit.")],
     "Not addressed. Transactional, and dependent on PAIN-06.")

pain("PAIN-13", "Coordination is synchronous and the tools are not joined up",
     "A full remote organisation coordinates by calls and improvised meetings, and "
     "the project tool is not connected to the CRM or to performance data.",
     "The audit names an invisible attention tax: constant context switching that "
     "prevents deep work and strategic thought.",
     [(LMI,
       "une coordination fortement synchrone",
       "The pattern, produced by having no central place and working fully remote."),
      (LMI,
       "il ne joue pas encore le rôle de système nerveux complet, car il n'est pas pleinement articulé au CRM et aux données de performance",
       "On Wrike: useful for tasks, not joined to the systems that hold the facts."),
      (LMI,
       "une \"taxe d'attention\" invisible est relevée",
       "The named cost.")],
     "Addressed obliquely. Answers that arrive without a meeting are the mechanism.")

pain("PAIN-14", "Executive time is absorbed by operational detail",
     "The Country Manager handles cancellations, missed payments and parent company "
     "requests personally.",
     "Strategy, positioning and partnership development are displaced by work that "
     "should not reach that desk.",
     [(LMI,
       "une surcharge de micro-gestion caractérise l'activité du Country Manager",
       "The finding."),
      (LMI,
       "cette immersion constante dans les détails opérationnels empiète systématiquement sur l'allocation de temps dédiée aux sujets stratégiques essentiels",
       "The cost, in the audit's own words.")],
     "Addressed obliquely, through PAIN-04 and PAIN-13.")

pain("PAIN-15", "Campaign and creative work is rebuilt each time",
     "The same mechanics recur every quarter without being captured as playbooks, "
     "recurring communication is manual, and creative briefs are uneven.",
     "Effort is spent reinventing rather than executing, and quality depends on who "
     "wrote the brief.",
     [(MKTG,
       "Les projets restent hétérogènes",
       "The finding, followed by the observation that the same mechanics recur each quarter."),
      (MKTG,
       "L'organisation tend à réinventer des approches au lieu de capitaliser sur les acquis.",
       "The cost."),
      (MKTG,
       "Les briefs créatifs sont inégaux : informations dispersées, allers-retours nombreux",
       "The brief quality problem, which the audit says structured forms would stabilise.")],
     "Addressed in part. A corpus that holds past campaigns is what capitalising on "
     "prior work requires.")

pain("PAIN-16", "Automation between production tools is fragmentary",
     "Wrike, Frame.io, exports, publication scheduling and statistics are joined by "
     "hand where they are joined at all.",
     "Repetitive work is done manually, error risk rises, and performance data is "
     "too costly to consolidate to be used.",
     [(AV,
       "Les automatisations entre Wrike, Frame.io, les exports, la planification des publications et la remontée des statistiques restent fragmentaires.",
       "The finding."),
      (AV,
       "Cette absence d'intégration fluide entraîne une perte de temps significative, une augmentation des risques d'erreurs humaines",
       "The consequence.")],
     "Related to PAIN-01. Kept separate because the cause is missing integration "
     "between production tools rather than duplicate entry into systems of record.")

pain("PAIN-17", "Irreplaceable creative assets have no tested recovery",
     "The NAS backup strategy is not written down as a 3-2-1 policy and there is no "
     "tested, documented recovery plan.",
     "Rushes, final edits and creative assets are irreplaceable. A NAS failure "
     "without a proven restore is permanent loss, production delay and a financial "
     "and reputational exposure.",
     [(AV,
       "La stratégie de sauvegarde des NAS n'est pas formalisée dans une politique claire de type \"3-2-1\"",
       "No written policy."),
      (AV,
       "ni dans un plan de reprise d'activité testé et documenté",
       "And no tested recovery plan."),
      (AV,
       "les rushes vidéo, les montages finaux et les actifs créatifs constituent des actifs critiques et irremplaçables",
       "Why it matters more here than for reproducible data.")],
     "Out of scope, and the most acute single risk in the corpus. Recorded here "
     "because it is cheap to fix and expensive to discover.")

pain("PAIN-18", "IT capacity is the binding constraint",
     "A small team carries the estate, the projects and a growing maintenance load "
     "at the same time.",
     "Maintenance absorbs the capacity that new projects need. The audit says so "
     "explicitly: unmanaged, it erodes the ability to deliver anything new.",
     [(DSI,
       "cette mission est exécutée avec un budget IT contraint et une équipe resserrée",
       "The information systems audit on its own resourcing."),
      (ITSYN,
       "le maintien en condition opérationnelle du SI absorbe une charge croissante qui doit être pilotée et dimensionnée, sous peine d'éroder la capacité à délivrer de nouveaux projets",
       "IT states the mechanism itself."),
      (DSI,
       "la recommandation consiste à ce que la DSI maximise l'effet de levier des briques standard, plutôt que de multiplier les développements spécifiques difficiles à maintenir dans la durée",
       "And draws the design conclusion: prefer standard components over bespoke code.")],
     "This is a constraint on every requirement, not a problem to be solved. It is "
     "the reason REQ-18 exists.")

pain("PAIN-19", "Two prior audits produced documents and no change",
     "Successive audits produced serious documents and no action, and the "
     "recommended platform was sized for a company several times larger than the "
     "team that would run it.",
     "Credibility. A third document that recommends rather than delivers will be "
     "read as the same failure repeating, and the corpus records that this is "
     "already how it is read internally.",
     [(PARETO,
       "Deux audits successifs ont produit des documents sérieux mais aucune action.",
       "The finding, stated by the current advisor about the previous ones."),
      (PARETO,
       "stack pour ETI de 500 personnes, alors que la DSI compte 5 personnes polyvalentes",
       "The sizing mismatch, naming Microsoft Fabric, Purview, Sentinel and Azure ML."),
      (PARETO,
       "aucun nouvel audit ne sera commandé",
       "The governing principle adopted in response."),
      (PARETO,
       "Refaire un audit, ça n'a pas bien de sens. Allons à la pratique.",
       "Attributed to Christophe Andanson, 31 March 2026.")],
     "Directly relevant. It sets the acceptance criterion for this work: something "
     "running, measured, in production.")

# --------------------------------------------------------------------------
# REQUIREMENTS
# --------------------------------------------------------------------------
R = []


def req(rid, title, statement, rationale, pains, evidence, verify, scope):
    R.append(dict(id=rid, title=title, statement=statement, rationale=rationale,
                  pains=pains, evidence=evidence, verify=verify, scope=scope))


req("REQ-01", "Classify every document before it can be read",
    "No document is available to an assistant until its sensitivity, its business "
    "category and whether it holds personal data have been determined and recorded.",
    "Access rules can only discriminate on properties that exist. Classification is "
    "what turns a pile of files into something a rule can act on.",
    ["PAIN-05"],
    [(CONTRAT,
      "Le Client est responsable de traitement",
      "The client is the controller, so the client must be able to say what categories of data it holds."),
     (CONTRAT,
      "Les catégories de données, finalités, durées et mesures de sécurité sont détaillées à l'Annexe 3",
      "Categories of data are a contractual artefact, not an internal convenience.")],
    "Query the classification of every ready document and assert none is null.",
    "In scope, built.")

req("REQ-02", "Decide access with a policy engine, never with the assistant",
    "The decision to allow, hold, deny or redact is taken by a deterministic engine "
    "over recorded classifications. The assistant is told the outcome and cannot "
    "influence it.",
    "A model asked to police itself will be talked out of it. Separating the "
    "decision from the thing being decided about is the whole mechanism.",
    ["PAIN-05"],
    [(JOBIFIT,
      "sans validation systématique des sorties",
      "Training names the absence of systematic validation as part of the ungoverned risk."),
     (DSI,
      "l'importance fondamentale de la validation humaine à chaque étape clé",
      "The information systems audit puts human validation at the centre of responsible use.")],
    "Attempt a read of a denied document through every tool and assert refusal on each path.",
    "In scope, built.")

req("REQ-03", "Let an administrator withhold any single document",
    "An administrator can exclude one named document from assistant access without "
    "deleting it, and the exclusion, its author and its reason are recorded.",
    "Policy handles categories. Judgement handles the single document that policy "
    "would allow and a human would not. Without this, the only tool for a one off "
    "is deletion, which destroys evidence.",
    ["PAIN-05", "PAIN-11"],
    [(CONTRAT,
      "contrôle d'accès nominatif",
      "Annexe 3 requires named access control, which presumes access is something that can be granted and withdrawn."),
     (JURI,
      "la sécurisation des accès et le contrôle de la conformité réglementaire",
      "Legal asks for exactly this control over contractual documents.")],
    "Exclude a document, then attempt to read it through every tool and assert refusal on each.",
    "In scope, built.")

req("REQ-04", "Log every read to a tamper evident journal",
    "Every call against the corpus appends to a hash chained log whose integrity can "
    "be recomputed from its own contents.",
    "Annexe 3 requires journalisation. A log that can be edited without trace is a "
    "record of what someone was willing to admit.",
    ["PAIN-05", "PAIN-10"],
    [(CONTRAT,
      "chiffrement en transit et au repos, contrôle d'accès nominatif, gestion des identifiants, sauvegardes régulières, cloisonnement, journalisation",
      "The full list of technical and organisational measures required by the DPA at Annexe 3."),
     (JOBIFIT,
      "Audit trail complet des interactions IA",
      "Training's own target architecture asks for a complete audit trail of AI interactions.")],
    "Recompute the chain from the stored rows and assert no fork and no break.",
    "In scope, built.")

req("REQ-05", "Record who, not only what",
    "Each journal entry names the actor: a person, a session, or an explicitly "
    "labelled system process.",
    "Annexe 3 says named access control. An unauthenticated console produces entries "
    "attributable to nobody, which cannot support a breach notification.",
    ["PAIN-05", "PAIN-10"],
    [(CONTRAT,
      "contrôle d'accès nominatif",
      "The requirement, verbatim, from Annexe 3."),
     (CONTRAT,
      "Notifier au Client toute violation de données dans un délai de soixante-douze (72) heures",
      "A 72 hour notification obligation is unmeetable if you cannot say whose access was involved.")],
    "Assert every journal row carries an actor kind and identifier, and that the "
    "console path is honestly labelled rather than attributed to a person.",
    "In scope, BUILT. Console entries now name the operator. Closing this also "
    "removed three audit calls that hardcoded the actor as the string \"admin\", "
    "claiming a person had acted when the system did not know who: the invented "
    "identity this requirement exists to prevent, sitting inside the audit trail. "
    "A refused mutation is journalled too, attributed to the anonymous caller and "
    "naming the path attempted.")

req("REQ-06", "Partition by entity and brand",
    "A rule can restrict a document to a named brand or legal entity, and a reader "
    "outside that partition cannot reach it.",
    "Annexe 3 requires cloisonnement. The group runs several brands and at least one "
    "foreign subsidiary, so the partition is real, not theoretical.",
    ["PAIN-05"],
    [(CONTRAT,
      "cloisonnement",
      "Named in the Annexe 3 list of required measures."),
     (ITSYN,
      "Sage 100C (compta, gestion co., Acs) – Multi sociétés",
      "The finance system is explicitly multi company, which is what makes partition necessary.")],
    "Set a brand restriction, then read as another brand and assert refusal.",
    "In scope, BUILT. `brand_in` is a condition in the rule schema, is offered to "
    "the policy compiler, and gates in the matcher. Closing it exposed a fail open "
    "that mattered more than the gap: the matcher used to ignore conditions it did "
    "not recognise, so a rule carrying `brand_in` matched every document, and so did "
    "any typo. An unenforceable rule now holds the document and names itself. "
    "See tests/test_vocabulary_and_partition.py.")

req("REQ-07", "Erase on request, and prove it",
    "A document can be destroyed on request, and the destruction produces a "
    "certificate that survives the document.",
    "Data subject rights require erasure. Erasure with no record cannot be "
    "demonstrated to a regulator, and the group publishes an address for these "
    "requests.",
    ["PAIN-05", "PAIN-10"],
    [("EXEMPLE DEVIS.pdf",
      "rgpd@planet-fitness.com",
      "The group publishes a data protection address on customer facing paperwork, so requests will arrive."),
     ("EXEMPLE DEVIS.pdf",
      "au référent RGPD de la Société PLANET FITNESS",
      "And names a data protection officer, which makes the obligation concrete.")],
    "Erase a document, assert the object and rows are gone and the certificate remains.",
    "In scope, built.")

req("REQ-08", "Answer the breach question in minutes",
    "For any window of time the system can state which documents were read, by "
    "whom, and which were refused.",
    "The DPA gives 72 hours to notify. Most of that budget is spent establishing "
    "what happened, and a system that cannot answer quickly spends it all.",
    ["PAIN-05"],
    [(CONTRAT,
      "Notifier au Client toute violation de données dans un délai de soixante-douze (72) heures",
      "The obligation and its clock, from Annexe 3.")],
    "Query the journal for a window and assert reads, refusals and actors are all recoverable.",
    "In scope, built.")

req("REQ-09", "Host in Europe and remain portable",
    "The corpus and the models that read it run on infrastructure the client can "
    "point at, and the client can leave with its data and its configuration.",
    "Sovereign European hosting is stated as a design property of the programme, not "
    "a preference, and portability is named as the guard against vendor lock in.",
    ["PAIN-05"],
    [(PARETO,
      "Hébergement souverain européen by design, code source remis à PFG.",
      "Stated as a property of the approach, together with source code handover."),
     ("Bartholdi_PFG_Programme_90jv6.pptx",
      "Principes de souveraineté et de portabilité (éviter la dépendance éditeur)",
      "Portability named explicitly in the target architecture deliverable.")],
    "Assert the deployment has no dependency that pins it to one hosting provider.",
    "In scope, partly built. The runtime is a single container; the assistant that "
    "reads it is a hosted service outside that boundary.")

req("REQ-10", "Publish a catalogue that says what the data means",
    "The assistant can retrieve, without guessing, a description of every queryable "
    "view in business language.",
    "An assistant that does not know what a table means will write a query that "
    "runs and answers the wrong question. The catalogue is what prevents a "
    "confident wrong answer.",
    ["PAIN-03", "PAIN-04"],
    [(RAF,
      "Chaque dataset devrait avoir un propriétaire identifié",
      "Finance asks for ownership per dataset, which is a catalogue property."),
     (RAF,
      "Un jeu restreint de mesures certifiées devrait être défini",
      "And for a restricted set of certified measures, which is the same idea for metrics.")],
    "Assert the catalogue lists every exposed view and that each has a description.",
    "In scope, built.")

req("REQ-11", "Map business vocabulary to storage",
    "A question posed in the business's own words resolves to the tables and joins "
    "that answer it, rather than to whichever table was mentioned.",
    "PFG's vocabulary is French, specific and inconsistent across directorates. "
    "Without a mapping, answers depend on which table the assistant happened to "
    "look at first.",
    ["PAIN-03", "PAIN-04", "PAIN-06"],
    [(RAF,
      "Ces indicateurs clés de performance (KPI) devraient être validés pour garantir une interprétation uniforme et fiable à travers toutes les entités du groupe",
      "Uniform interpretation across entities is exactly what a semantic layer provides."),
     (LMI,
      "un glossaire officiel Les Mills Italy est maintenu et régulièrement mis à jour",
      "The corpus already contains the idea of a maintained controlled vocabulary, for translation.")],
    "Pose a question in business terms and assert the resolved query touches the "
    "views the catalogue says are relevant.",
    "In scope, partly built. Schema profiling, grain and relationship derivation "
    "run; entity and metric derivation do not, because no extraction backend is bound.")

req("REQ-12", "Keep the metadata taxonomy controlled",
    "Classification values come from a declared, versioned vocabulary, and a value "
    "outside it is rejected rather than stored.",
    "The corpus already carries the defect this prevents. Two spellings of the same "
    "category exist today, which means any count grouped by category is wrong.",
    ["PAIN-03", "PAIN-06"],
    [(EQUIP,
      "Le référentiel produits de l'organisation apparaît hétérogène",
      "The same failure, in the business's own reference data, with consequences the audit itemises."),
     (RAF,
      "afin d'éviter toute disparité ou confusion et d'assurer une cohérence dans les informations partagées",
      "Finance states the purpose of a controlled vocabulary directly.")],
    "Group documents by business category and assert no two values differ only by "
    "spelling or case.",
    "In scope, BUILT. app/vocabulary.py holds every vocabulary as a universal core "
    "plus a tenant extension supplied as data. The live corpus went from nine "
    "category values including two spellings of one, to eight canonical values, and "
    "from two entity types to twelve. Two labels were renamed rather than argued "
    "with: `programme` collided with the word program and drew software into itself, "
    "`club` collided with the generic sense of an organisation.")

req("REQ-13", "Make every answer cite its source",
    "An answer names the documents it rests on, and the reader can open them.",
    "An uncited answer cannot be checked, and an answer that cannot be checked "
    "cannot be used in a regulated process.",
    ["PAIN-04", "PAIN-10", "PAIN-11", "PAIN-15"],
    [(ACQ,
      "la véracité des informations est vérifiée, et toute inexactitude est éliminée en s'appuyant sur des sources fiables et à jour",
      "Acquisition already treats source backed verification as a required control step."),
     (MKTG,
      "Chaque production passe par une validation humaine formelle et rigoureuse avant diffusion",
      "Marketing requires human validation before publication, which requires something to validate against.")],
    "Assert every tool response carries the document identifiers it drew on.",
    "In scope, built.")

req("REQ-14", "Say what was withheld",
    "When policy or an exclusion removes material from an answer, the answer says "
    "so rather than quietly returning less.",
    "Silent truncation is the failure mode that destroys trust in a governed "
    "corpus, because the reader cannot distinguish absence of evidence from "
    "evidence withheld.",
    ["PAIN-05", "PAIN-04"],
    [(JOBIFIT,
      "sans validation systématique des sorties",
      "The ungoverned pattern is unvalidated output. The governed one must be legible about its own limits.")],
    "Exclude a document that matches a query and assert the response names the "
    "withholding without disclosing the content.",
    "In scope, built.")

req("REQ-15", "Ingest transactional rows, not only documents",
    "Rows with a schema and a grain are ingested as rows, keeping their types and "
    "their key, alongside documents that are chunked.",
    "The two highest scoring initiatives in the Pareto are transactional. A corpus "
    "that only holds documents cannot serve them, which bounds the product's reach "
    "regardless of how well it handles documents.",
    ["PAIN-01", "PAIN-02", "PAIN-12"],
    [(PARETO,
      "Réception, OCR via AI Builder, import Sage avec circuits d'approbation.",
      "The second ranked initiative is an invoice pipeline into the accounting system."),
     (PARETO,
      "Scoring prédictif clubs prospects, enrichissement B2B",
      "The first ranked initiative is predictive scoring over CRM records.")],
    "Ingest a table and assert its rows keep their types and their key.",
    "In scope, not built. Every row in the corpus today is a document.")

req("REQ-16", "Connect to systems on a schedule, and declare freshness",
    "Sources are read on a stated schedule, and each source declares how fresh it "
    "is expected to be so staleness can be reported against expectation.",
    "Today everything arrives by hand. A corpus that cannot report its own "
    "staleness reproduces PAIN-02 inside the tool meant to relieve it.",
    ["PAIN-01", "PAIN-02", "PAIN-03", "PAIN-15", "PAIN-16"],
    [(PARETO,
      "Les rapports remontent en J+10 à J+15.",
      "The latency the product must not reproduce."),
     (ITSYN,
      "Salesforce (Sales + Marketing Cloud)",
      "Named among the key software, and one of the systems that would have to be read on a schedule.")],
    "Assert each registered source declares a schedule and a freshness expectation, "
    "and that staleness is computed against the expectation.",
    "In scope, not built. Thirty two systems are registered; none is connected.")

req("REQ-17", "Derive lineage from the data",
    "The record of what was transformed into what is computed from the corpus, not "
    "drawn by hand.",
    "A hand drawn diagram is true until the next release. Lineage that is computed "
    "cannot drift from the pipeline it describes.",
    ["PAIN-10", "PAIN-11"],
    [(JURI,
      "Des processus de journalisation rigoureux sont mis en place pour",
      "Legal treats rigorous journalisation as a compliance control."),
     (RAF,
      "ce qui permet une traçabilité complète et facilite grandement les audits internes et externes",
      "Finance states why traceability matters: it is what makes an audit cheap.")],
    "Assert the lineage response is computed from live counts and that node counts "
    "match direct queries.",
    "In scope, built.")

req("REQ-18", "Run within the capacity of the team that will own it",
    "Operating the system requires no data engineer, no data scientist and no "
    "platform the current team does not already run.",
    "This is the lesson of PAIN-19 stated as a constraint. A correct architecture "
    "that nobody on site can operate has the same outcome as no architecture.",
    ["PAIN-18", "PAIN-19"],
    [(PARETO,
      "La DSI dispose de 5 personnes polyvalentes, sans data engineer ni data scientist",
      "The staffing reality against which any proposal is judged."),
     (PARETO,
      "Six cas d'usage IA en six mois auraient demandé 8 à 10 ETP data, indisponibles.",
      "The arithmetic that killed the previous plan."),
     (DSI,
      "la recommandation consiste à ce que la DSI maximise l'effet de levier des briques standard",
      "And the design principle the information systems audit drew from it.")],
    "Count the runtime dependencies and the operational actions required per week, "
    "and assert both are within a single container and a single administrator.",
    "In scope, built. One container, one administrator action to connect.")

req("REQ-19", "Deliver something running, and measure it against a baseline",
    "The engagement ends with software in production whose effect is measured "
    "against a before state, not with a recommendation.",
    "PAIN-19 says two audits already produced documents. The contract makes "
    "production the deliverable, and the corpus records the promise explicitly.",
    ["PAIN-19"],
    [("Bartholdi_PFG_Programme_90jv6.pptx",
      "Pas de POC qui dort dans un répertoire.",
      "The commitment, in the programme's own words."),
     ("Bartholdi_PFG_Programme_90jv6.pptx",
      "Baseline + gain réel",
      "Measurement against a baseline is a named phase, days 70 to 85."),
     (CONTRAT,
      "A/B testing de la solution et mesure du gain en environnement réel.",
      "And the same obligation in the signed contract, phase 3.")],
    "Assert a baseline was captured before deployment and that the same measure is "
    "recomputed after.",
    "In scope, not built. No baseline has been captured.")

req("REQ-20", "Authenticate the console",
    "A person reaching the administration console identifies themselves before they "
    "can change a policy or withhold a document.",
    "REQ-05 requires named actors. An open console makes the most consequential "
    "actions in the system the least attributable ones.",
    ["PAIN-05"],
    [(CONTRAT,
      "contrôle d'accès nominatif",
      "The Annexe 3 requirement applies to the administration surface, not only to the read path."),
     (CONTRAT,
      "gestion des identifiants",
      "Credential management is named in the same list of required measures.")],
    "Assert an unauthenticated request cannot change a policy or an exclusion.",
    "In scope, BUILT. Every route that changes governance state requires a named "
    "operator; reads stay open, because the requirement is about who may ACT, and "
    "a console nobody can read is a console nobody checks. Fails closed: an empty "
    "operator list means nobody is authorised yet, not that the door is off its "
    "hinges. Operators are a name and a password hash rather than an identity "
    "provider, because REQ-18 constrains this and the rest of the app only ever "
    "sees a ledger.Actor, so swapping the module changes nothing else.")

req("REQ-21", "Work in French first",
    "Classification, extraction, search and answers work in French to the standard "
    "expected in English, and the interface language does not degrade the result.",
    "Twenty of twenty one documents in the corpus are French. An English first "
    "product would be a demonstration, not a tool.",
    ["PAIN-04", "PAIN-13"],
    [(LMI,
      "Mémoires de traduction",
      "The corpus treats language handling as an engineering concern with quality gates, not an afterthought."),
     (LMI,
      "un glossaire officiel Les Mills Italy est maintenu et régulièrement mis à jour",
      "And maintains controlled French and Italian terminology deliberately.")],
    "Assert classification and search quality on French documents matches the "
    "English baseline on a held out set.",
    "In scope, partly built. Classification runs on French; entity extraction has "
    "no backend bound at all, in any language.")

# --------------------------------------------------------------------------
# RENDERING
# --------------------------------------------------------------------------
BY_PAIN = {p["id"]: p for p in P}
for r in R:
    for pid in r["pains"]:
        assert pid in BY_PAIN, f"{r['id']} cites unknown {pid}"
PAIN_TO_REQ = {p["id"]: [r["id"] for r in R if p["id"] in r["pains"]] for p in P}


def w(path, body):
    full = os.path.join(HERE, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as fh:
        fh.write(body.rstrip() + "\n")
    return path


def ev_block(evidence):
    out = []
    for src, quote, gloss in evidence:
        out.append(f"**{src}**\n\n> {quote}\n\n{gloss}\n")
    return "\n".join(out)


def wrap(t, width=88):
    return "\n".join(textwrap.fill(par, width) for par in t.split("\n"))


written = []

for p in P:
    reqs = PAIN_TO_REQ[p["id"]]
    reqline = ("\n".join(f"- [{rid}](../requirements/{rid}.md) {next(r['title'] for r in R if r['id']==rid)}"
                         for rid in reqs)
               if reqs else "None. See *Disposition* below.")
    body = f"""# {p['id']} {p['title']}

{wrap(p['summary'])}

## What it costs

{wrap(p['cost'])}

## Evidence

{ev_block(p['evidence'])}
## Disposition

{wrap(p['disposition'])}

## Requirements derived from this pain

{reqline}

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
"""
    written.append(w(f"pains/{p['id']}.md", body))

for r in R:
    painline = "\n".join(
        f"- [{pid}](../pains/{pid}.md) {BY_PAIN[pid]['title']}" for pid in r["pains"])
    body = f"""# {r['id']} {r['title']}

## Requirement

{wrap(r['statement'])}

## Why

{wrap(r['rationale'])}

## Evidence

{ev_block(r['evidence'])}
## How to verify it

{wrap(r['verify'])}

## Status

{wrap(r['scope'])}

## Pains this answers

{painline}

---

Derived from the corpus, not from any earlier deliverable. Every quotation above
is checked against the database by `tests/verify_analysis.py`.
"""
    written.append(w(f"requirements/{r['id']}.md", body))

# ------------------------------------------------------------------ objective
OBJ = """# The business objective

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
"""
written.append(w("OBJECTIVE.md", OBJ))

# -------------------------------------------------------------------- corpus
rows = "\n".join(
    f"| {n} | {c} | {s} | {ch:,} | {d} |"
    for n, d, c, s, ch in sorted(CORPUS, key=lambda x: -x[4]))
CORP = f"""# The corpus this analysis is derived from

Twenty two documents were uploaded. Twenty one are live and one was erased on
request, which is why the erasure certificate exists and the document does not.
907,311 characters of extracted text across 162 chunks.

Twenty of the twenty one are French. One is English.

## Inventory

| Document | Category | Sensitivity | Chars | What it is |
|---|---|---|---|---|
{rows}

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
"""
written.append(w("CORPUS.md", CORP))

# -------------------------------------------------------------------- index
UNCOVERED = [p for p in P if not PAIN_TO_REQ[p["id"]]]
_n = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven"}
uncovered_para = (
    f"{_n.get(len(UNCOVERED), len(UNCOVERED))} of the {len(P)} pains have no requirement "
    "against them. That is deliberate, and it is the most useful thing in this "
    "document. "
    + ", ".join(f"[{q['id']}](pains/{q['id']}.md)" for q in UNCOVERED)
    + " are real, evidenced, and outside what a governed corpus can do. Recording "
    "them without claiming them is what keeps the rest credible, and it is the "
    "direct lesson of [PAIN-19](pains/PAIN-19.md)."
) if UNCOVERED else "Every pain has at least one requirement against it."

matrix = "\n".join(
    f"| [{p['id']}](pains/{p['id']}.md) | {p['title']} | "
    + (", ".join(f"[{r}](requirements/{r}.md)" for r in PAIN_TO_REQ[p['id']]) or "*none*")
    + " |" for p in P)
rmatrix = "\n".join(
    f"| [{r['id']}](requirements/{r['id']}.md) | {r['title']} | "
    + ", ".join(f"[{p}](pains/{p}.md)" for p in r["pains"])
    + f" | {r['scope'].split('.')[0]}. |" for r in R)

IDX = f"""# PFG pains, requirements and objective

Derived from the twenty one live documents in the PFG corpus. Nothing here is
sourced from an earlier deliverable of ours: every claim is traced to a verbatim
quotation from a client document, and the quotations are machine checked against
the database.

- [The business objective](OBJECTIVE.md)
- [The corpus, and its defects](CORPUS.md)
- [Verification](VERIFICATION.md)
- {len(P)} pains in [`pains/`](pains/)
- {len(R)} requirements in [`requirements/`](requirements/)

## The process used

1. Enumerate the corpus from the database rather than from the upload folder, so
   erased and excluded documents are visible as such.
2. Extract every passage stating a problem, by content rather than by section
   heading, because the twelve audits do not share a section vocabulary.
3. Cluster the passages into distinct pains, keeping a pain separate wherever its
   root cause differs, even when the symptom looks similar.
4. Derive the objective from the three documents that state it, and check that
   they agree.
5. Derive requirements from pains and from the contractual constraints, so that
   each requirement has both a business reason and a source.
6. Check coverage in both directions, and check every quotation resolves.

## Pain to requirement

| Pain | | Requirements |
|---|---|---|
{matrix}

## Requirement to pain

| Requirement | | Pains | Status |
|---|---|---|---|
{rmatrix}

## What this analysis does not claim

{uncovered_para}

---

Regenerate with `python3 docs/analysis/_generate.py`. Verify with
`python3 tests/verify_analysis.py`.
"""
written.append(w("README.md", IDX))

# ------------------------------------------------------------- verification
VER = f"""# Verification

The question this file answers is whether the analysis is comprehensive, and
whether it is true. Those are different, and the second one is harder, so it is
checked mechanically rather than asserted.

Run it:

```
python3 tests/verify_analysis.py
```

## What is checked

**Every quotation is re-read out of the database.** Each blockquote in these
{{len(P) + len(R) + 3}} files is attributed to a named source document. The
verifier pulls that document's extracted text from the corpus and asserts the
quotation is a verbatim substring, after normalising whitespace, curly quotes
and unicode form on both sides. A citation cannot decay into a paraphrase
without failing.

This is the check that matters, because the standing rule on this project is
that a prior deliverable is never a source. Re-deriving from the corpus is only
meaningful if the derivation is enforced.

**Structure.** Every pain states what it costs and carries evidence. Every
requirement states how it would be verified and declares its build status.

**Traceability in both directions.** Every requirement traces to at least one
pain. Every pain either traces to a requirement or is listed in the index as out
of scope, with the reason.

**Corpus coverage.** Every document in the corpus is either cited as evidence or
accounted for in [CORPUS.md](CORPUS.md) with the reason it is not.

**The client's own problem list.** The five transversal irritants named in the
Pareto synthesis are each matched to a pain, and the string is confirmed present
in the deck. The six Pareto initiatives are each confirmed present, and the two
top ranked ones are confirmed to be addressed as a declared scope boundary
rather than silently omitted.

## What this found in the first draft

Two real defects, both in work produced for this analysis, both caught by the
citation check rather than by review.

**A quotation that was not in the corpus.** The first draft of
[OBJECTIVE.md](OBJECTIVE.md) carried the phrase `constats bons, préconisations
irréalistes` as a characterisation of how a previous audit was received. It does
not appear anywhere in the twenty one documents. It came from an earlier
deliverable, which is precisely the failure mode the rule against sourcing from
prior work exists to prevent. It is gone, replaced by what the corpus does say
about the previous audits, which is more specific and better evidenced.

**Seven quotations attributed to the wrong document.** Also in OBJECTIVE.md,
several quotations from the IT synthesis and the Pareto deck sat under a heading
whose last named source was the contract. The quotations were real; the
attribution was wrong. Every section now names its source before quoting it.

Both were found because the check is mechanical. Neither would have been found
by reading, because both read perfectly well.

## Known limits of this verification

It checks that a quotation exists in the document it is attributed to. It does
not check that the quotation is representative of that document, that the gloss
beneath it is a fair reading, or that the pain it supports is correctly bounded.
Those remain matters of judgement, and the glosses are written so a reader can
disagree with them against the same evidence.

It also cannot check the four omissions recorded in [CORPUS.md](CORPUS.md).
Where the corpus is silent, this analysis is silent, and says so.

---

{{len(P)}} pains, {{len(R)}} requirements, one objective, {{len(CORPUS)}} documents.
"""
written.append(w("VERIFICATION.md", VER))



print(f"{len(written)} files written under docs/analysis/")
print(f"  {len(P)} pains, {len(R)} requirements, objective, corpus, index")
uncovered = [p['id'] for p in P if not PAIN_TO_REQ[p['id']]]
print(f"  pains with no requirement: {', '.join(uncovered) if uncovered else 'none'}")
