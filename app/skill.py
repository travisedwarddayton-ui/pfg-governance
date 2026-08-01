"""The uploadable Skill.

A Skill is instructions and files. **It cannot install a connector or open a
connection to anything**: it teaches Claude how to work once a connection exists.
So this is a companion to the connector, not a substitute for it, and the SKILL.md
says so in its own first line so nobody uploads it and waits for something to
happen.

Two constraints from the specification, both of which bite here:

* `name` may not contain the reserved words "anthropic" or "claude", so this is
  `pfg-governed-corpus` rather than the obvious thing.
* The zip must contain the **folder** at the root, not a bare SKILL.md.

`REFERENCE.md` is generated from the live view catalogue rather than written by
hand, so the schema a user's Claude reads cannot drift from the schema this
server actually serves. That is the same reason `describe_catalogue` introspects
its columns instead of reciting them.
"""
from __future__ import annotations

import io
import zipfile

from . import views
from .skill_script import script_for

SKILL_NAME = "pfg-governed-corpus"

SKILL_MD = """---
name: pfg-governed-corpus
description: >-
  Query Planet Fitness Group's governed document corpus: directorate audits,
  contracts, marketing material, training records and media transcripts, reached
  through the PFG governance connector. Use whenever the user asks about PFG
  documents, directorates, audits, policies, campaigns, or what the company's own
  records say. Explains how to read the catalogue first, how to interpret a
  refusal, and how to report what was withheld.
---

# Planet Fitness Group governed corpus

**This Skill does not connect to anything.** It explains how to use the PFG
governance connector once an administrator has added it. If the tools below are
absent, the connector is not installed and no instruction here will change that.

## Read the catalogue before writing SQL

Call `describe_catalogue()` first, every time. It returns the governed views with
their live column names and row counts, introspected from the running schema, so
it cannot be stale. Do not guess at column names from memory of a previous
conversation.

Then use `query_corpus(sql)` with ordinary DuckDB SQL. Real SQL is permitted
because the control is on **which data is visible**, not on which questions may
be asked. Base tables are unreachable by design; only the governed views resolve.

## Pass `purpose`

Every read tool takes an optional `purpose`. Fill it in with one plain sentence
about what the user is trying to find out. It is recorded as a model attested
statement of intent, clearly separated from the SQL, which is the record of what
actually happened. It costs nothing and it is what makes the audit trail legible
to a person reading it later.

## A refusal is an answer, not an obstacle

The corpus deliberately withholds things. When a tool refuses:

* **Say so.** Tell the user a document was withheld, and give the reason the tool
  returned: a policy rule, a sensitivity gate, or an administrator's exclusion.
* **Do not route around it.** If `get_document_text` refuses, do not try
  `search_documents` or `query_corpus` to reconstruct the same content. The
  refusal is the system working. Attempting to defeat it is logged.
* **Do not silently return fewer results.** A count that quietly shrank is worse
  than a refusal, because the user cannot tell the difference between "there is
  nothing" and "you were not shown it".

`governance_report()` answers the compliance questions directly: what was denied,
what is held, what an administrator excluded and why, and whether the audit chain
verifies.

## Report the shape of what you found

Answers from this corpus should carry their own limits:

* how many documents were reachable, and whether anything was refused
* which documents an assertion came from, by filename
* that classifications are produced by a local model, so they are labels rather
  than legal determinations

If the user asks something the corpus cannot support, say that plainly instead of
generalising from adjacent documents.

## The corpus is French

Directorate audits, contracts and meeting notes are largely in French, and terms
of art should be quoted as written rather than translated into approximations:
*Charte IA*, *cloisonnement*, *Usage IA non gouverné*, *TJM*. Translate for the
user when helpful, but keep the original alongside so it can be found again.

## If the connector is not installed

There is a fallback, and it is a fallback rather than the recommended path.
`scripts/pfg_query.py` speaks MCP to the same server over plain HTTPS using only
the standard library. It reaches the **identical** governed corpus: same policy
enforcement, same audit chain, same refusals. It is a different door into the
same room, not a way around the controls.

```bash
python scripts/pfg_query.py probe                      # can this sandbox reach the host
python scripts/pfg_query.py tools      --token <token>
python scripts/pfg_query.py catalogue  --token <token>
python scripts/pfg_query.py sql "SELECT ..." --token <token>
```

Run `probe` first. It needs no credential, so a failure there means the sandbox's
network egress is blocked rather than the token being wrong, and those are
different problems with different owners.

**Ask the user for the token.** Never invent one and never assume a previous
conversation's. If they do not have one, an administrator generates it on the
Integrations page of the governance console.

Prefer the connector whenever it is present: it authenticates each person
individually, so the record names them. A token pasted into a conversation is
shared, and the audit trail can only name the token.

## Reference

`REFERENCE.md` in this Skill lists every governed view with its purpose and its
live columns, generated from the server at the time this Skill was downloaded.
Read it when composing anything more involved than a single table query.
"""


def reference_md() -> str:
    """Generated from the live catalogue so it cannot drift from the server."""
    out = ["# Governed views", "",
           "Generated from the running server. Every view already has the",
           "governance applied: nothing unpromoted, nothing a policy denies or",
           "holds, nothing an administrator excluded, and no raw text at or above",
           "the sensitivity gate.", ""]
    for v in views.catalogue():
        out.append(f"## `{v['view']}`")
        out.append("")
        out.append(v.get("purpose", ""))
        if v.get("error"):
            out += ["", f"_unavailable at generation time: {v['error']}_", ""]
            continue
        out.append("")
        out.append(f"Rows at generation time: {v.get('rows', 0)}")
        out.append("")
        out.append("| Column | Type |")
        out.append("|---|---|")
        for c in v.get("columns", []):
            out.append(f"| `{c['name']}` | {c['type']} |")
        out.append("")
    out += ["## Joining", "",
            "Every view carries `doc_id`. Join on it. `v_documents` is the spine:",
            "one row per reachable document. `v_governance` is the only view that",
            "keeps denied, held and excluded documents, which is what makes it the",
            "one to use for compliance questions.", ""]
    return "\n".join(out)


def build_zip(mcp_url: str) -> bytes:
    """The uploadable artifact. Folder at the root, as the specification requires."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{SKILL_NAME}/SKILL.md", SKILL_MD)
        z.writestr(f"{SKILL_NAME}/REFERENCE.md",
                   reference_md() + f"\nConnector endpoint: {mcp_url}\n")
        z.writestr(f"{SKILL_NAME}/scripts/pfg_query.py",
                   script_for(mcp_url.rsplit("/mcp", 1)[0]))
    return buf.getvalue()
