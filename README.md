# PFG AI Governance, PoC

A single Docker container that lets a client upload any file, classifies and
governs it locally, and exposes the approved result to Claude over MCP.

The commercial point: it **is** the data warehouse. A client with no warehouse
qualifies, because the container ships one.

```
UI ──upload──▶ MinIO quarantine
                  │
                  ▼
          LangGraph pipeline ── local vLLM, never Claude
                  │
                  ├─ extract (pdf, docx, pptx, xlsx, text, image, video, audio)
                  ├─ keyframes + whisper transcript for A/V
                  ├─ classify sensitivity + personal data types
                  ├─ extract entities
                  ├─ ENFORCE the client's own compiled policy rules
                  └─ promote ──▶ MinIO governed ──▶ DuckDB views
                                                        │
                                              MCP server (12 tools)
                                                        │
                                                     Claude
```

## Run it

Requires a vLLM (or any OpenAI compatible endpoint) reachable from the container.

```bash
docker compose up -d --build
open http://localhost:8123          # UI
```

`docker-compose.yml` uses a **user defined network on purpose**: this host's ufw
allows the model port on `br+` interfaces, and the default bridge is `docker0`,
which does not match. Compose networks get `br-*` names and do.

| Endpoint | |
|---|---|
| **https://pfg.realtimedata.ai** | public UI |
| **https://pfg.realtimedata.ai/mcp/** | public MCP, OAuth protected (trailing slash) |
| `http://localhost:8123` | UI, local |
| `http://localhost:8123/mcp/` | MCP, local |
| `http://localhost:8123/health` | health, model status, audit chain |
| `http://localhost:9101` | MinIO console |

## Connecting Claude

**claude.ai** Settings, Connectors, Add custom connector, URL
`https://pfg.realtimedata.ai/mcp/`. Leave the OAuth Client ID blank: the server
implements **Dynamic Client Registration**, so claude.ai registers itself. You
will be sent to an approval page and asked for the access passphrase.

**Claude Code** `claude mcp add --scope user --transport http pfg
https://pfg.realtimedata.ai/mcp/` then `/mcp` in a session to run the OAuth flow.

The passphrase is `OAUTH_PASSPHRASE` in `docker-compose.yml`. If unset a random
one is generated at boot and printed to the container log, so the endpoint is
never unintentionally open.

### Why there is an OAuth server at all

claude.ai will not add a custom connector without one. It probes
`/.well-known/oauth-protected-resource`, then attempts Dynamic Client
Registration; a 404 there produces *"Couldn't register with pfg's sign-in
service"*. CAO on this host has OAuth but no DCR, which is why its client ID had
to be entered by hand. This one implements DCR so that step disappears.

Verified end to end against the public URL: discovery 200, unauthenticated `/mcp`
401 with a `WWW-Authenticate` challenge naming the resource metadata, DCR issues
a client, PKCE S256 enforced, wrong passphrase 401, authorisation code redeemed
once and replay refused, bogus token 401, valid token 200. Every one of those
decisions is in the audit log.

Design points worth keeping if this is productised:

* tokens are **our own**, bound to our resource URI, and the audience is
  re-checked on every request, so a token minted elsewhere on the host cannot be
  replayed here
* `redirect_uri` matching is **exact**; prefix matching is how open redirects happen
* PKCE **S256 required**, so an intercepted redirect alone is useless
* 401 means no valid token, 403 means valid token without rights

## Deployment and reboot persistence

Public hostname is a Cloudflare **named tunnel**, built to match the as-built
pattern already used by apostles and nyu on this host.

| Piece | |
|---|---|
| Tunnel | `pfg`, id `d7a420b2-1224-41a4-84af-a47fc039bb78`, remotely managed |
| Ingress | `pfg.realtimedata.ai` to `http://localhost:8123` |
| DNS | CNAME `pfg` to `<tunnel-id>.cfargotunnel.com`, proxied |
| Service | `cloudflared-pfg.service`, enabled, `--protocol http2` |
| Boot delay | drop-in copied from apostles: ordered after Proton VPN plus a 20s settle |
| Watchdog | added to `cf-tunnel-watchdog.sh`, heals the zombie-connection boot bug |
| Token | `~/.config/cloudflare/pfg-tunnel-token`, mode 600 |

Survives reboot through three independent things, all verified enabled:
`docker.service` enabled at boot, the container carries
`restart: unless-stopped`, and `cloudflared-pfg.service` is enabled.

`--protocol http2` is mandatory on this host. Without it the tunnel comes up but
the edge serves 1033.

**One dependency to know about.** The container does not depend on vLLM to start.
If the model is unreachable after a reboot the app still comes up and the
pipeline **fails closed**: every document classifies as `confidential` with
`contains_personal_data: true` rather than being wrongly cleared.

## The governance model

**Nothing is queryable until it has been classified and has passed the client's
own policy.** The guarantee is structural, not procedural: a file is written to
the `pfg-quarantine` bucket on arrival and is only moved to `pfg-governed` by the
`promote` node, which is reachable only through `classify` then `enforce_policy`.

### Policy as data

An admin writes or uploads a policy in plain language. A LangGraph flow compiles
it into a constrained rule schema. **The model writes the rule, a deterministic
engine enforces it.** No model sits in the enforcement path.

Rules land **pending** and enforce nothing until a human switches them on. That
is the oversight step, and it is AI Act Article 14 expressed as a toggle rather
than a paragraph in a manual.

Verified end to end: *"No PHI or health data of any kind may be uploaded"*
compiles to

```json
{"action": "deny_ingest", "severity": "block",
 "when": {"sensitivity_in": ["personal","special_category"],
          "personal_data_types_any": ["health"]}}
```

and a medical record then reaches `DENIED by policy 'deny_phi_health_data'.
Object deleted, text purged, audit kept.`

### Query anything, of approved data only

Claude gets **real SQL** via `query_corpus`, but only against the governed views
in `views.py`. The control moved from which QUESTIONS may be asked to which DATA
is visible. Base tables are unreachable:

```
SELECT * FROM documents   ->  refused: 'documents' is not a governed view
DELETE FROM v_documents   ->  refused: only SELECT and WITH queries are permitted
```

`doc_access` materialises the current policy decision per document and is
refreshed on ingest and whenever a rule is toggled, so the views always reflect
the rules enforcing right now.

### Content deduplication

The object key **is** the SHA-256, so the store never holds two copies. That is not
enough on its own: without a check the database still gains a second row, the file
is classified twice (paid for twice), counted twice in the corpus, and returned
twice to Claude. `ingest` therefore hashes first and looks for an existing copy
before doing any work.

A re-upload short circuits the entire pipeline: no extraction, no model call, no
second row. The governance case is the one that matters, and it is verified:

```
medical.txt  ->  DUPLICATE of 6590e251... (medical.txt, denied). Not reprocessed.
                 already refused by policy, still refused
```

Content that policy already refused stays refused **without** being re-read by a
model, and the re-attempt is written to the audit log with both filenames and the
hash. Only `ready`, `held` and `denied` count as prior copies, so a `failed`
ingest can be retried.

### Audit

Hash chained. Each entry carries the hash of its predecessor, so tampering is
detectable by recomputation rather than merely prevented by configuration. That
is portable across storage backends and demonstrable to an auditor.
`governance_report()` returns the chain verification inline.

## Two bugs worth knowing about

**1. `guided_json` is silently ignored by current vLLM.** It returns HTTP 200
with unconstrained output instead of erroring, so a `try/except` around it never
falls through. The classifier produced plausible JSON with invented field names,
the rules matched nothing, and a health record sailed through as `allow`.
`response_format={"type":"json_schema"}` is genuinely enforced. `json_call()` now
also verifies the required keys came back, because a silently ignored constraint
still yields valid JSON.

**2. Two model calls need one vocabulary.** The classifier emitted
`medical_conditions`; the compiled rule said `health`; nothing matched. Both
sides are now pinned to `config.PERSONAL_DATA_TYPES`. A controlled vocabulary is
not tidiness here, it is the thing that makes policy as data work at all.

## Layout

| File | |
|---|---|
| `app/graph.py` | ingestion StateGraph: ingest, probe, extract, chunk, classify, entities, persist, enforce_policy, deny/hold/promote, embed |
| `app/policy.py` | policy compilation graph + the deterministic rule engine |
| `app/views.py` | governed views, the boundary for open SQL |
| `app/mcp_server.py` | 12 MCP tools, six checks per call |
| `app/media.py` | keyframes (scene detection) and whisper transcription |
| `app/embed.py` | embeddings in DuckDB via the vss extension |
| `app/integrations.py` | registry of every PFG system with its planned extraction node |
| `app/extractors.py` | deterministic per format extraction |

## Deliberate choices

**Keyframes, not every frame.** A 10 minute clip at 25fps is 15 000 frames and
adjacent frames carry almost no extra information. Scene detection first,
interval sampling as fallback. Same information, roughly 1/500th of the cost.

**Local model for classification, Claude only for answers.** The variable
inference bill is what breaks a flat annual licence, and personal data gets
classified locally and never crosses a boundary.

**Per task models.** `LLM_MODEL_POLICY` and `LLM_MODEL_CLASSIFY` are separate.
Policy compilation is rare and high stakes, so use the best model. Classification
is every file, so use the smallest that holds the schema.

**Fails closed everywhere.** Model unavailable, classification failure, or an
unreadable file all yield `confidential` + `contains_personal_data: true`.

## Known limits

- Embeddings need an OpenAI compatible embeddings endpoint. `ENABLE_EMBEDDINGS=0`
  in compose; `semantic_search` falls back to keyword and says so.
- Whisper runs CPU `base` by default because this host's 4090 is fully committed
  to vLLM. Set `WHISPER_DEVICE=cuda` in production and give it its own capacity.
- No vision model on keyframes yet. Frames are extracted and stored in
  `pfg-derived`, so captioning can be added without reprocessing sources.
- Integrations are a registry, not connectors. Each row names the LangGraph node
  to build.
- **MinIO** is used because it was specified. Its community edition entered
  maintenance mode in December 2025 (security fixes case by case) and is AGPLv3,
  which is worth legal review before shipping inside a licensed artifact. The
  code only uses the S3 API, so the store is swappable.
