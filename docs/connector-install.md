# Installing the connector from a button: what it would take

A decision record. The question asked was *"what are the steps to add the
connection automatically via a button"*, and the answer is worth writing down
because the reasoning matters more than the conclusion.

## The requirement, decomposed

For a button in our app to place a connector into somebody's claude.ai account,
**all five** of these must hold. This is not a checklist of nice things; each one
is load bearing, and any single failure means the button cannot exist.

| | Requirement | Reality |
|---|---|---|
| **R1** | A programmatic surface exists on the target: an API, or a URL scheme that carries the payload | **Fails.** No connector write API. No documented parameter on the add dialog |
| **R2** | We can act on the user's behalf against that surface | **Fails.** There is no "sign in with Claude". Anthropic is not an identity provider for third party apps |
| **R3** | A permission scope exists covering "create a connector" | **Fails.** The Admin API covers organisations, workspaces, members, keys, usage and cost. No connector endpoints |
| **R4** | The organisation's policy permits it | Holds, but see below. On Enterprise, connectors are deliberately administrator controlled |
| **R5** | It fails safe when any of the above is unavailable | Ours. Already satisfied |

**Two independent failures, R1 and R2, both owned by Anthropic.** No amount of
effort on our side closes either. The button, as literally specified, is not
buildable against claude.ai on the web at any level of investment.

Everything below follows from taking that seriously rather than working around it.

## R4 is not an obstacle, it is the answer

The interesting failure is the one that is not a failure. Connectors on Team and
Enterprise are administrator controlled **on purpose**: an Owner adds one under
Admin settings and it appears in every member's list. That is not friction in the
way of per user installation. It is a statement that per user installation is not
the intended model at all.

Which reframes the goal. The verb we want is not *install it into their account*.
It is **make it already be there when they log in**. That verb is reachable, and
half of it is ours to build.

For PFG that is already the difference between seventy actions and one.

## The file route, which is better than a button

Asked afterwards: can we hand them a file? For Claude Code, **yes**. For the
audience that matters here, **no**, and it is worth being clear about why this
section exists at all: the mechanism was found first and the justification came
afterwards. Claude Code is four premium licences in IT. The twelve directorates
are on the web app, which reads no file. This is a footnote that was briefly
mistaken for an answer.

`managed-mcp.json` is read from a system path and Claude Code then loads **only**
the servers it names. Pushed by Intune, Group Policy or Jamf, the corpus is simply
present for every user with no address to find and nothing to add.

| Platform | Path |
|---|---|
| Windows (Intune, Group Policy) | `C:\Program Files\ClaudeCode\managed-mcp.json` |
| macOS (Jamf, configuration profile) | `/Library/Application Support/ClaudeCode/managed-mcp.json` |
| Linux and WSL | `/etc/claude-code/managed-mcp.json` |

`Download managed-mcp.json` on the Integrations page emits it, and
`/api/connect/deployment` returns the paths and the caveats.

**What it controls, stated accurately.** With that file present `claude mcp add`
refuses outright: *"enterprise MCP configuration is active and has exclusive
control over MCP servers"*. So Claude Code reaches no MCP server the
administrator has not approved.

I first wrote that this addressed `Usage IA non gouverné` and the twenty five
people in shadow IT. **That was wrong and it shipped in the UI before it was
caught.** PFG's shadow IT is thirty five ChatGPT accounts on Planet Fitness
addresses, people pasting into a browser. This file restricts MCP servers inside
Claude Code. The two do not touch. It is a real control over one surface used by
four people, and nothing more.

**It carries no credential, deliberately.** The documentation warns that any user
on the machine can read the file, and a shared secret would also destroy the point
of the ledger: each person authenticates as themselves, so the record names them
rather than naming the file.

Two limits, stated so nobody rediscovers them:

* **Claude Code only.** claude.ai on the web reads no file. Its equivalent is the
  organisation connector added once in the admin console.
* **It suppresses claude.ai connectors** unless `allowAllClaudeAiMcps` is set in a
  managed settings source, which needs Claude Code v2.1.149 or later.

### A Skill can reach the server itself, and it is governed

Tested rather than assumed. `scripts/pfg_query.py` inside the Skill speaks MCP to
the same server over plain HTTPS with **only the standard library**, because the
sandbox's default egress is package managers only and anything needing
`pip install` would fail for an unrelated reason.

It works, and the important result is what it does **not** bypass:

```
SELECT * FROM documents  ->  refused: 'documents' is not a governed view
audit:  mcp.query_corpus.refused   actor: skill route test
        mcp.query_corpus           actor: skill route test
```

Same policy enforcement, same refusals, same chain, named separately in the
record. A different door into the identical governed room.

**Tested from a real claude.ai session, and it is blocked by default.** The probe
returned `403` with `x-deny-reason: host_not_allowed`. That is the sandbox's own
egress proxy, whose allowlist covers package managers and GitHub only. A valid
token would fail identically, one layer earlier. So the Skill fallback needs an
administrator to allow the host under Organization settings, Capabilities,
network egress. It is an org wide setting change, which is a bigger ask than
adding the connector.

**My error attribution was wrong and sent the wrong person looking.** The script
treated any `HTTPError` as proof it had reached the origin, so it reported an
allowlist denial as "something at the edge rejected this, ours to fix". An
intercepting proxy answers with a status of its own and at that layer it is
indistinguishable from the application refusing. The headers are what separate
them, so attribution now runs on those: `x-deny-reason` or a bare 403 with no
`cf-ray` means the sandbox blocked it and the owner is an administrator; a
`cf-ray` means it reached our edge; anything else means it reached the
application. Verified against a simulated proxy as well as the live path.

**One finding that would have wasted a day.** The first run returned `403` from
the public URL, and the script reported it as blocked network egress. It was not.
Cloudflare 403s the literal default agent `Python-urllib/3.x`; every other value
passes, including none at all. The script now sets a `User-Agent`, and `probe`
distinguishes `HTTPError` from `URLError`, because "reached the host and was
refused" is ours to fix while "could not open a connection" is the
administrator's. Reporting one as the other sends the wrong person looking.

**The remaining weakness is identity, not plumbing.** This route needs a token
pasted into a conversation, so the record can only name the token. The connector
authenticates each person, so it names the person. Prefer the connector; keep
this for when there is no connector to prefer.

### MCPB desktop extensions do not apply

Worth ruling out since the name suggests otherwise. MCP Bundles package **local
stdio servers that run on the user's device**, and Anthropic's own guidance sends
internet hosted services to remote MCP instead. Ours is a remote HTTPS server, so
a bundle is the wrong shape for it.

## What we should not build

Stated so it is not rediscovered later as a clever idea.

* **Driving the user's claude.ai session with their credentials.** It requires a
  client to hand their Claude login to the governance product they bought to
  avoid exactly that. It breaks on their Azure AD SSO and MFA anyway. It is a
  scrape of an SPA that changes weekly. And it saves one keystroke.
* **A browser extension that injects into claude.ai.** Technically works, same
  objection at a lower volume, plus an enterprise deployment problem.
* **Anthropic's Claude Code OAuth client ID.** People do extract and reuse it.
  It is unauthorised and it would be fatal in a licensed product.

## The steps

### Phase 1, ours, no external dependency

Implement [Enterprise-Managed Authorization](https://modelcontextprotocol.io/extensions/auth/enterprise-managed-authorization)
(`io.modelcontextprotocol/enterprise-managed-authorization`). The client obtains
an ID-JAG from the enterprise IdP and exchanges it with us for an access token.
The user is **never redirected to our authorisation endpoint**.

1. **Accept the grant.** `urn:ietf:params:oauth:grant-type:jwt-bearer` at
   `/oauth/token`, taking the ID-JAG in `assertion`.
2. **Trust configuration.** Per IdP: issuer, JWKS URI, permitted audiences, clock
   skew. Cache the JWKS and handle key rotation.
3. **Validate the assertion.** Signature against the IdP JWKS; `iss` is a
   configured issuer; `aud` is our resource URI; `exp` and `nbf`; and a `jti`
   replay guard. The ledger already gives us a transactional place to record
   spent `jti` values, which is exactly the read modify write that needs
   serialising.
4. **Map claims to our Actor.** `sub` is the primary stable identifier, so it
   becomes `actor_id`. `email` becomes the label and the account linking fallback
   for identities that predate EMA, as the spec directs. Group or scope claims
   become `scope`.
5. **Declare the extension** in the authorisation metadata so a client knows to
   use the enterprise flow rather than the interactive one.
6. **Publish a resource descriptor** so an enterprise admin console can configure
   policy against this server.
7. **Tests, all of them refusals as well as the happy path.** Valid ID-JAG issues
   a token; wrong audience refused; expired refused; replayed `jti` refused;
   unknown issuer refused. Every refusal in the chain with its reason.

Tractable, because the hard parts exist: an OAuth 2.1 server, audience binding
already enforced per request, and a ledger that carries identity per call.

**Why this is worth doing before anyone asks for it.** The assertion carries a
named person and their groups. `actor_id` stops being `console` and becomes an
employee; `scope` stops defaulting to `Group` and becomes the directorate. Those
are the *contrôle d'accès nominatif* and *cloisonnement* clauses of article 9,
currently satisfied with an honest placeholder and a default.

### Phase 2, ours, needs a test IdP

8. Stand up a free Okta developer tenant, configure it as the trusted issuer, and
   run the flow end to end. **We can prove EMA works without PFG and without
   waiting for Entra.** Do not claim the capability until this passes.

### Phase 3, blocked on Anthropic

9. **Client side EMA support for Microsoft Entra.** The specification is IdP
   agnostic and names Azure AD explicitly; the Okta only limitation is Claude's
   client support at launch. PFG runs a Microsoft estate, so this is the gate.
   Ask for the timeline rather than guess at it.
10. **Ask for a parameter on the add dialog.** A single query parameter carrying
    the server URL would turn the button we already have into a true one click
    for every user not covered by EMA. It is the cheapest possible change on
    their side and we are certainly not the only ones who want it.

### Phase 4, blocked on PFG

11. Their DSI registers the connector in Entra and scopes it to directorate
    groups. At that point a new starter has the governed corpus on day one and an
    leaver loses it at deprovisioning, both without anyone touching this app.

### Worth doing now, cheap

12. **Test whether the dialog already honours an undocumented parameter.** Twenty
    minutes with a logged in browser. If one works the button becomes one click
    today; if none do we lose nothing, because the address is already on the
    clipboard. This is an experiment with a recorded result, not a guess shipped
    as a feature.

## Sequencing

Phase 1 has no dependencies and should start regardless of the answer to phase 3,
because it is the only route to real nominative identity and that obligation is
already signed. Phase 2 proves it. Phase 3 is a conversation, not work. Phase 4 is
a morning of their DSI's time once phase 3 lands.

Until then, the honest state is the one the Integrations panel already shows: one
paste by an administrator, once, covering everyone.
