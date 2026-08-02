# PFG pains, requirements and objective

Derived from the twenty one live documents in the PFG corpus. Nothing here is
sourced from an earlier deliverable of ours: every claim is traced to a verbatim
quotation from a client document, and the quotations are machine checked against
the database.

- [The business objective](OBJECTIVE.md)
- [The corpus, and its defects](CORPUS.md)
- [Verification](VERIFICATION.md)
- 19 pains in [`pains/`](pains/)
- 21 requirements in [`requirements/`](requirements/)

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
| [PAIN-01](pains/PAIN-01.md) | The same information is entered into several systems by hand | [REQ-15](requirements/REQ-15.md), [REQ-16](requirements/REQ-16.md) |
| [PAIN-02](pains/PAIN-02.md) | Indicators arrive ten to fifteen days late | [REQ-15](requirements/REQ-15.md), [REQ-16](requirements/REQ-16.md) |
| [PAIN-03](pains/PAIN-03.md) | Spreadsheets outside the systems, and no single reference | [REQ-10](requirements/REQ-10.md), [REQ-11](requirements/REQ-11.md), [REQ-12](requirements/REQ-12.md), [REQ-16](requirements/REQ-16.md) |
| [PAIN-04](pains/PAIN-04.md) | Support is not industrialised and the knowledge is scattered | [REQ-10](requirements/REQ-10.md), [REQ-11](requirements/REQ-11.md), [REQ-13](requirements/REQ-13.md), [REQ-14](requirements/REQ-14.md), [REQ-21](requirements/REQ-21.md) |
| [PAIN-05](pains/PAIN-05.md) | Artificial intelligence is already in use and no one governs it | [REQ-01](requirements/REQ-01.md), [REQ-02](requirements/REQ-02.md), [REQ-03](requirements/REQ-03.md), [REQ-04](requirements/REQ-04.md), [REQ-05](requirements/REQ-05.md), [REQ-06](requirements/REQ-06.md), [REQ-07](requirements/REQ-07.md), [REQ-08](requirements/REQ-08.md), [REQ-09](requirements/REQ-09.md), [REQ-14](requirements/REQ-14.md), [REQ-20](requirements/REQ-20.md) |
| [PAIN-06](pains/PAIN-06.md) | Product and pricing reference data is heterogeneous | [REQ-11](requirements/REQ-11.md), [REQ-12](requirements/REQ-12.md) |
| [PAIN-07](pains/PAIN-07.md) | Quoting and site layout depend on individual expertise | *none* |
| [PAIN-08](pains/PAIN-08.md) | Planning is done by hand on combinatorial problems | *none* |
| [PAIN-09](pains/PAIN-09.md) | Cancellations and unpaid invoices are handled after the fact | *none* |
| [PAIN-10](pains/PAIN-10.md) | Regulatory proof is assembled by hand | [REQ-04](requirements/REQ-04.md), [REQ-05](requirements/REQ-05.md), [REQ-07](requirements/REQ-07.md), [REQ-13](requirements/REQ-13.md), [REQ-17](requirements/REQ-17.md) |
| [PAIN-11](pains/PAIN-11.md) | The contract lifecycle has no traceable history | [REQ-03](requirements/REQ-03.md), [REQ-13](requirements/REQ-13.md), [REQ-17](requirements/REQ-17.md) |
| [PAIN-12](pains/PAIN-12.md) | Digital acquisition cannot be joined to the pipeline | [REQ-15](requirements/REQ-15.md) |
| [PAIN-13](pains/PAIN-13.md) | Coordination is synchronous and the tools are not joined up | [REQ-21](requirements/REQ-21.md) |
| [PAIN-14](pains/PAIN-14.md) | Executive time is absorbed by operational detail | *none* |
| [PAIN-15](pains/PAIN-15.md) | Campaign and creative work is rebuilt each time | [REQ-13](requirements/REQ-13.md), [REQ-16](requirements/REQ-16.md) |
| [PAIN-16](pains/PAIN-16.md) | Automation between production tools is fragmentary | [REQ-16](requirements/REQ-16.md) |
| [PAIN-17](pains/PAIN-17.md) | Irreplaceable creative assets have no tested recovery | *none* |
| [PAIN-18](pains/PAIN-18.md) | IT capacity is the binding constraint | [REQ-18](requirements/REQ-18.md) |
| [PAIN-19](pains/PAIN-19.md) | Two prior audits produced documents and no change | [REQ-18](requirements/REQ-18.md), [REQ-19](requirements/REQ-19.md) |

## Requirement to pain

| Requirement | | Pains | Status |
|---|---|---|---|
| [REQ-01](requirements/REQ-01.md) | Classify every document before it can be read | [PAIN-05](pains/PAIN-05.md) | In scope, built. |
| [REQ-02](requirements/REQ-02.md) | Decide access with a policy engine, never with the assistant | [PAIN-05](pains/PAIN-05.md) | In scope, built. |
| [REQ-03](requirements/REQ-03.md) | Let an administrator withhold any single document | [PAIN-05](pains/PAIN-05.md), [PAIN-11](pains/PAIN-11.md) | In scope, built. |
| [REQ-04](requirements/REQ-04.md) | Log every read to a tamper evident journal | [PAIN-05](pains/PAIN-05.md), [PAIN-10](pains/PAIN-10.md) | In scope, built. |
| [REQ-05](requirements/REQ-05.md) | Record who, not only what | [PAIN-05](pains/PAIN-05.md), [PAIN-10](pains/PAIN-10.md) | In scope, partly built. |
| [REQ-06](requirements/REQ-06.md) | Partition by entity and brand | [PAIN-05](pains/PAIN-05.md) | In scope, not built. |
| [REQ-07](requirements/REQ-07.md) | Erase on request, and prove it | [PAIN-05](pains/PAIN-05.md), [PAIN-10](pains/PAIN-10.md) | In scope, built. |
| [REQ-08](requirements/REQ-08.md) | Answer the breach question in minutes | [PAIN-05](pains/PAIN-05.md) | In scope, built. |
| [REQ-09](requirements/REQ-09.md) | Host in Europe and remain portable | [PAIN-05](pains/PAIN-05.md) | In scope, partly built. |
| [REQ-10](requirements/REQ-10.md) | Publish a catalogue that says what the data means | [PAIN-03](pains/PAIN-03.md), [PAIN-04](pains/PAIN-04.md) | In scope, built. |
| [REQ-11](requirements/REQ-11.md) | Map business vocabulary to storage | [PAIN-03](pains/PAIN-03.md), [PAIN-04](pains/PAIN-04.md), [PAIN-06](pains/PAIN-06.md) | In scope, partly built. |
| [REQ-12](requirements/REQ-12.md) | Keep the metadata taxonomy controlled | [PAIN-03](pains/PAIN-03.md), [PAIN-06](pains/PAIN-06.md) | In scope, not built. |
| [REQ-13](requirements/REQ-13.md) | Make every answer cite its source | [PAIN-04](pains/PAIN-04.md), [PAIN-10](pains/PAIN-10.md), [PAIN-11](pains/PAIN-11.md), [PAIN-15](pains/PAIN-15.md) | In scope, built. |
| [REQ-14](requirements/REQ-14.md) | Say what was withheld | [PAIN-05](pains/PAIN-05.md), [PAIN-04](pains/PAIN-04.md) | In scope, built. |
| [REQ-15](requirements/REQ-15.md) | Ingest transactional rows, not only documents | [PAIN-01](pains/PAIN-01.md), [PAIN-02](pains/PAIN-02.md), [PAIN-12](pains/PAIN-12.md) | In scope, not built. |
| [REQ-16](requirements/REQ-16.md) | Connect to systems on a schedule, and declare freshness | [PAIN-01](pains/PAIN-01.md), [PAIN-02](pains/PAIN-02.md), [PAIN-03](pains/PAIN-03.md), [PAIN-15](pains/PAIN-15.md), [PAIN-16](pains/PAIN-16.md) | In scope, not built. |
| [REQ-17](requirements/REQ-17.md) | Derive lineage from the data | [PAIN-10](pains/PAIN-10.md), [PAIN-11](pains/PAIN-11.md) | In scope, built. |
| [REQ-18](requirements/REQ-18.md) | Run within the capacity of the team that will own it | [PAIN-18](pains/PAIN-18.md), [PAIN-19](pains/PAIN-19.md) | In scope, built. |
| [REQ-19](requirements/REQ-19.md) | Deliver something running, and measure it against a baseline | [PAIN-19](pains/PAIN-19.md) | In scope, not built. |
| [REQ-20](requirements/REQ-20.md) | Authenticate the console | [PAIN-05](pains/PAIN-05.md) | In scope, not built. |
| [REQ-21](requirements/REQ-21.md) | Work in French first | [PAIN-04](pains/PAIN-04.md), [PAIN-13](pains/PAIN-13.md) | In scope, partly built. |

## What this analysis does not claim

Five of the 19 pains have no requirement against them. That is deliberate, and it is the most useful thing in this document. [PAIN-07](pains/PAIN-07.md), [PAIN-08](pains/PAIN-08.md), [PAIN-09](pains/PAIN-09.md), [PAIN-14](pains/PAIN-14.md), [PAIN-17](pains/PAIN-17.md) are real, evidenced, and outside what a governed corpus can do. Recording them without claiming them is what keeps the rest credible, and it is the direct lesson of [PAIN-19](pains/PAIN-19.md).

---

Regenerate with `python3 docs/analysis/_generate.py`. Verify with
`python3 tests/verify_analysis.py`.
