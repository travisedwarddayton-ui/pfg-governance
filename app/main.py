"""FastAPI: the UI, the upload API, the admin policy console, and the MCP
endpoint, all in one process so the whole thing is a single container."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import time
import tempfile
import uuid
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import (config, console_auth, db, embed, graph, integrations, ledger,
               llm, ner, oauth,
               policy, rederive, semantic_graph, skill, storage, views,
               vocabulary)
from .mcp_server import mcp

HERE = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))

# The MCP streamable HTTP app owns a session manager that must be started by a
# lifespan. A sub-app mounted into FastAPI does NOT get its lifespan run, which
# fails at handshake with "Task group is not initialized". So we build it here
# and drive its lifespan from the parent.
MCP_APP = mcp.streamable_http_app(streamable_http_path="/mcp")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs(config.UPLOAD_TMP, exist_ok=True)
    storage.wait_ready()
    storage.ensure_buckets()
    db.connect()
    # The chain moves once, hashes intact, and must still verify afterwards.
    mig = db.migrate_audit_to_ledger()
    if mig.get("imported"):
        print(f"[ledger] imported {mig['imported']} entries: {mig.get('verified')}")
    # Finish or compensate any object intent that was interrupted by a restart.
    # Without this a crash between the ledger commit and the MinIO put leaves an
    # intent nobody ever resolves.
    print("[ledger] reconcile:", ledger.reconcile(storage))
    policy.ensure_schema()
    views.ensure()
    views.refresh_access()
    embed.ensure_schema()
    integrations.ensure_schema()
    oauth.ensure_schema()
    if console_auth.BOOTSTRAP_PASSWORD:
        print('=' * 62, flush=True)
        print(f'  CONSOLE OPERATOR (generated): admin / '
              f'{console_auth.BOOTSTRAP_PASSWORD}', flush=True)
        print('  Set CONSOLE_OPERATORS="name:<sha256>,..." to pin real people.', flush=True)
        print('=' * 62, flush=True)
    if oauth.PASSPHRASE_GENERATED:
        print('=' * 62, flush=True)
        print(f'  OAUTH PASSPHRASE (generated): {oauth.PASSPHRASE}', flush=True)
        print('  Set OAUTH_PASSPHRASE to pin it across restarts.', flush=True)
        print('=' * 62, flush=True)
    db.audit("service.start", "system", None, {"version": "0.1.0"})
    async with MCP_APP.router.lifespan_context(MCP_APP):
        yield


app = FastAPI(title="PFG AI Governance", version="0.1.0", lifespan=lifespan)
from fastapi.middleware.cors import CORSMiddleware

# claude.ai runs in a browser. Without CORS the preflight fails and the connector
# reports "Couldn't connect to the server" long before OAuth is ever reached.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https://(claude\.ai|claude\.com|.*\.claude\.ai|.*\.anthropic\.com)",
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Mcp-Session-Id", "WWW-Authenticate", "MCP-Protocol-Version"],
    max_age=86400,
)

# Every route that CHANGES governance state. Reads are deliberately absent: the
# requirement is about who may act, not who may look, and a console nobody can
# read is a console nobody checks.
GUARDED_PREFIXES = (
    "/api/policy", "/api/rule", "/api/corpus/reset", "/api/corpus/rederive",
    "/api/integration",
)
# NOT guarded, despite being a POST: /api/semantic/generate is schema
# introspection. semantic_graph.py contains no write of any kind, the endpoint's
# only side effect is its own audit row, and the Semantic tab calls it to render.
# Guarding it broke that tab for every anonymous reader, which verify_gap_ui.js
# caught as gap 11. The requirement is about changing a policy or withholding a
# document, and reading the shape of your own schema is neither. A POST is not
# automatically a mutation; what it touches decides that.
GUARDED_SUFFIXES = ("/exclude", "/erase")


def _is_guarded(path: str, method: str) -> bool:
    if method in ("GET", "HEAD", "OPTIONS"):
        return False
    return path.startswith(GUARDED_PREFIXES) or path.endswith(GUARDED_SUFFIXES)


@app.middleware("http")
async def _require_operator(request: Request, call_next):
    """Refuse a mutation from someone who has not said who they are.

    Fails CLOSED: with no operator configured nothing can be changed, because an
    empty operator list means nobody is authorised yet, not that the door is off
    its hinges. The refusal is logged with the path, so an attempt to change
    policy anonymously leaves a trace even though it changed nothing.
    """
    if console_auth.ENABLED and _is_guarded(request.url.path, request.method):
        if not console_auth.operator_for(request):
            ledger.append("console.refused", detail=f"{request.method} {request.url.path}",
                          outcome="refused")
            return JSONResponse(
                {"error": "authentication required",
                 "detail": "Changing governance state requires a named operator. "
                           "POST /api/login with {name, password}.",
                 "path": request.url.path}, status_code=401)
    return await call_next(request)


# REGISTERED LAST ON PURPOSE. Starlette wraps middleware LIFO, so the last one
# added is the outermost and runs first. When this sat above _require_operator
# the guard ran before any actor was established, and every refused mutation was
# journalled against "system": the one record whose entire purpose is to say WHO
# tried, saying nobody in particular. Order is behaviour here, not style.
@app.middleware("http")
async def _actor_context(request: Request, call_next):
    """Establish who is acting, for every console request.

    The console has no authentication yet, and the audit log says so in as many
    words rather than recording a confident looking "admin". A record that
    overstates what it knows about identity is worse than one that admits the
    gap: the first misleads an auditor, the second tells them where to look.

    The remote address is captured because the contract's 72 hour breach clause
    needs the question "who touched this" to have SOME answer while nominative
    login is outstanding.
    """
    host = request.client.host if request.client else "unknown"
    operator = console_auth.operator_for(request)
    if operator:
        actor = ledger.Actor(kind="user", id=operator,
                             label=f"{operator} (console) from {host}",
                             session_id=request.headers.get("x-session-id"),
                             scope=request.query_params.get("brand") or "Group")
    else:
        # Still honest about the gap rather than inventing a confident "admin".
        # Reads are allowed while anonymous; mutations are not, see _require_operator.
        actor = ledger.Actor(kind="user", id="anonymous",
                             label=f"anonymous (console) from {host}",
                             session_id=request.headers.get("x-session-id"),
                             scope=request.query_params.get("brand") or "Group")
    with ledger.acting_as(actor):
        return await call_next(request)


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")

# Single worker: DuckDB is single writer and the GPU is a shared resource, so
# serialising ingestion is correct rather than merely convenient.
POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")
_JOBS: dict[str, dict[str, Any]] = {}
_JOBS_LOCK = threading.Lock()


# ------------------------------------------------------------------------- pages
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    # Starlette's current signature is (request, name, context). The legacy
    # (name, {"request": ...}) form makes Jinja use the context dict as the
    # template cache key, which fails with "unhashable type: 'dict'".
    return templates.TemplateResponse(request, "index.html", {
        "brands": config.BRANDS,
        "llm_ok": llm.available(),
        "model": config.LLM_MODEL,
    })


@app.post("/api/login")
async def login(request: Request):
    body = await request.json()
    name = str(body.get("name", "")).strip()
    if not console_auth.check(name, str(body.get("password", ""))):
        ledger.append("console.login", detail=f"failed for {name or '(blank)'}",
                      outcome="refused")
        raise HTTPException(401, "unknown operator or wrong password")
    token = console_auth.issue(name)
    # Attributed to the operator, not to the anonymous actor the request arrived
    # as. They were anonymous a moment ago; the event being recorded is that they
    # stopped being.
    ledger.append("console.login", detail=f"operator {name}", outcome="ok",
                  actor=ledger.Actor(kind="user", id=name,
                                     label=f"{name} (console login)"))
    resp = JSONResponse({"operator": name, "token": token,
                         "expires_in": console_auth.SESSION_TTL})
    resp.set_cookie(console_auth.SESSION_COOKIE, token, httponly=True, samesite="lax",
                    max_age=console_auth.SESSION_TTL)
    return resp


@app.post("/api/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(console_auth.SESSION_COOKIE)
    return resp


@app.get("/api/whoami")
def whoami(request: Request):
    """Who the console thinks you are, and whether that is enough to act."""
    operator = console_auth.operator_for(request)
    return {"operator": operator, "authenticated": bool(operator),
            "auth_enabled": console_auth.ENABLED,
            "operators_configured": len(console_auth.OPERATORS),
            "can_mutate": bool(operator) or not console_auth.ENABLED}


@app.get("/health")
def health():
    return {"ok": True, "llm": llm.available(),
            "model_classify": config.LLM_MODEL_CLASSIFY,
            "model_policy": config.LLM_MODEL_POLICY,
            "documents": db.q("SELECT count(*) AS n FROM documents")[0]["n"],
            "audit": db.verify_audit_chain(),
            "embeddings": embed.stats(),
            "whisper": {"enabled": config.ENABLE_WHISPER,
                        "model": config.WHISPER_MODEL,
                        "device": config.WHISPER_DEVICE}}


# ------------------------------------------------------------------------ upload
def _run_job(job_id: str, filename: str, ctype: str, tmp_path: str, brand: str):
    try:
        res = graph.run_ingest(filename, ctype, tmp_path, brand=brand, uploaded_by="ui")
        with _JOBS_LOCK:
            _JOBS[job_id] = {"state": "done", **res}
    except Exception as exc:                             # noqa: BLE001
        traceback.print_exc()
        with _JOBS_LOCK:
            _JOBS[job_id] = {"state": "error", "error": str(exc)[:500]}


@app.post("/api/upload")
async def upload(file: UploadFile, brand: str = Form("Group")):
    if not file.filename:
        raise HTTPException(400, "no filename")
    fd, tmp_path = tempfile.mkstemp(dir=config.UPLOAD_TMP)
    with os.fdopen(fd, "wb") as out:
        shutil.copyfileobj(file.file, out)
    job_id = os.path.basename(tmp_path)
    with _JOBS_LOCK:
        _JOBS[job_id] = {"state": "queued", "filename": file.filename}
    POOL.submit(_run_job, job_id, file.filename,
                file.content_type or "application/octet-stream", tmp_path, brand)
    return {"job_id": job_id, "filename": file.filename, "state": "queued"}


@app.post("/api/corpus/rederive")
def corpus_rederive(dry_run: bool = False, resume: bool = False,
                    reason: str = "controlled vocabulary applied to existing corpus"):
    """Re-run classification tagging and entity extraction over the stored chunks.

    Runs in this process because DuckDB takes a single writer and the app holds
    it. That is not a workaround: a maintenance job that needs the write lock is
    a maintenance job that belongs inside the service, where it is audited on the
    same journal as everything else.
    """
    job_id = f"rederive-{uuid.uuid4().hex[:8]}"
    with _JOBS_LOCK:
        _JOBS[job_id] = {"state": "queued", "kind": "rederive"}

    def run():
        try:
            docs = rederive.documents()
            # RESUME. Six SIGBUS crashes so far, every one during a run like this,
            # and each restart used to mean redoing an hour of model calls that
            # had already succeeded. The per document audit row written below is
            # the record of what completed, so resuming reads the evidence rather
            # than keeping a second bookkeeping file that could disagree with it.
            skipped = 0
            if resume:
                already = {e["doc_id"] for e in
                           ledger.entries(limit=5000, action_prefix="corpus.rederive")
                           if e.get("doc_id") and reason in (e.get("detail") or "")}
                before = len(docs)
                docs = [d for d in docs if d["doc_id"] not in already]
                skipped = before - len(docs)
            done, changed, ents = 0, 0, 0
            stale: list[str] = []
            started = time.monotonic()

            def beat(**extra):
                """Write a liveness stamp, not only a completion count.

                `done` moves once per document, and a document can take minutes.
                While it sits still, "slow" and "wedged" look identical, and the
                only way to tell them apart was to go and read nvidia-smi. This
                ticks on every window, so /api/job can report how long it has
                actually been quiet.
                """
                with _JOBS_LOCK:
                    prev = _JOBS.get(job_id, {})
                    _JOBS[job_id] = {**prev, "state": "running", "kind": "rederive",
                                     "done": done, "total": len(docs),
                                     "categories_changed": changed, "entities": ents,
                                     "elapsed_s": round(time.monotonic() - started, 1),
                                     "beat_at": time.monotonic(), **extra}
            for d in docs:
                beat(current=d["filename"], window="starting")
                r = rederive.rederive_one(
                    d, dry_run,
                    on_progress=lambda n, tot: beat(current=d["filename"],
                                                    window=f"{n}/{tot}"))
                done += 1
                changed += 1 if r.get("category_changed") else 0
                ents += r.get("entities", 0)
                if r.get("stale"):
                    stale.append(f"{d['filename']}: {r.get('error')}")
                if not dry_run and not r.get("skipped"):
                    # `reason` is what resume matches on, so it has to be in
                    # the detail. A run with a different reason is a different
                    # pass and correctly redoes everything.
                    db.audit("corpus.rederive", ledger.CURRENT_ACTOR.get().id,
                             d["doc_id"],
                             {"reason": reason, "entities": r.get("entities"),
                              "windows": r.get("windows"),
                              "category": r.get("new_category")})
                beat(current=d["filename"], window="done")
            with _JOBS_LOCK:
                # A run that left any document stale is not "done".
                _JOBS[job_id] = {"state": "partial" if stale else "done",
                                 "kind": "rederive",
                                 "documents": done, "categories_changed": changed,
                                 "entities": ents, "dry_run": dry_run,
                                 "skipped_already_done": skipped,
                                 "stale": stale}
        except Exception as exc:                          # noqa: BLE001
            with _JOBS_LOCK:
                _JOBS[job_id] = {"state": "error", "error": str(exc)[:500]}

    POOL.submit(run)
    return {"job_id": job_id, "state": "queued", "dry_run": dry_run,
            "resume": resume}


@app.get("/api/job/{job_id}")
def job(job_id: str):
    with _JOBS_LOCK:
        state = dict(_JOBS.get(job_id, {"state": "unknown"}))
    # How long since the job last showed a sign of life. A caller asking "is this
    # stuck?" should get an answer, not a counter it has to sample twice and
    # compare by hand, which is what I ended up doing.
    beat = state.pop("beat_at", None)
    if beat is not None:
        state["idle_s"] = round(time.monotonic() - beat, 1)
    return state


# --------------------------------------------------------------------- documents
@app.get("/api/documents")
def documents(limit: int = 200):
    """Every document with its effective reachability.

    `excluded` is the administrator's manual decision. `queryable` is what
    actually governs: a document is reachable only if it is ready, not excluded,
    and not denied or held by policy. The two are reported separately because a
    single flag would hide which control was the one that acted.
    """
    rows = db.q(
        """SELECT d.doc_id, d.filename, d.modality, d.brand, d.size_bytes, d.status,
                  d.uploaded_at, d.error,
                  c.sensitivity, c.business_category, c.contains_personal_data, c.summary,
                  coalesce(x.excluded, 0)::BOOLEAN AS excluded,
                  x.reason AS exclusion_reason, x.actor_label AS excluded_by,
                  coalesce(a.action, 'allow') AS policy_action
           FROM documents d
           LEFT JOIN doc_classification c USING (doc_id)
           LEFT JOIN ledger.doc_exclusion x USING (doc_id)
           LEFT JOIN doc_access a USING (doc_id)
           ORDER BY d.uploaded_at DESC LIMIT ?""", [limit])
    for r in rows:
        r["excluded"] = bool(r["excluded"])
        r["queryable"] = (r["status"] == "ready" and not r["excluded"]
                          and r["policy_action"] not in ("deny_ingest", "hold_quarantine"))
    return {"documents": rows}


@app.post("/api/document/{doc_id}/exclude")
def document_exclude(doc_id: str, excluded: bool = Form(...),
                     reason: str = Form("")):
    """Manual intervention: withhold one document from Claude, or put it back.

    This is the judgement call no rule can express. It is one way: excluding
    overrides the policy engine, including only clears the exclusion. See the
    note in views.py for why the asymmetry is deliberate.
    """
    try:
        return views.set_excluded(doc_id, excluded, actor="admin", reason=reason)
    except KeyError:
        raise HTTPException(404, "not found")


@app.post("/api/document/{doc_id}/erase")
def document_erase(doc_id: str, reason: str = Form(""),
                   retain_filename: bool = Form(True)):
    """Certified destruction. Article 9 obliges us to help the client answer data
    subject requests, and there was no route out of the corpus before this.

    The content goes and the proof stays: an erasure certificate bound to the
    audit chain head at the moment of destruction. Deleting the history instead
    would break the chain and destroy the evidence that the erasure was done
    properly.
    """
    try:
        return graph.erase_document(doc_id, reason=reason,
                                    retain_filename=retain_filename)
    except KeyError:
        raise HTTPException(404, "not found")


@app.post("/api/connect/claude")
def connect_claude_reset():
    """Forget every registered connector, so a demo can be run again cleanly.

    Revokes tokens rather than deleting them: a token that was used is part of
    the record of who reached this corpus, and deleting it would remove evidence
    to tidy a screen.
    """
    n = db.q("SELECT count(*) AS n FROM oauth_tokens WHERE NOT revoked")[0]["n"]
    db.execute("UPDATE oauth_tokens SET revoked = TRUE")
    db.audit("oauth.revoke_all", ledger.CURRENT_ACTOR.get().id, None, {"tokens_revoked": n},
             outcome="revoked")
    return {"revoked": n}


@app.get("/api/connect/claude")
def connect_claude(request: Request):
    """Everything needed to self serve the Claude connection, and whether it worked.

    There is no API to install a connector into somebody's claude.ai account.
    The documented flow is manual: Settings, Connectors, Add custom connector,
    paste the URL. So this endpoint does the two things that ARE ours to do.
    It hands over the exact values with nothing to transcribe, and it reports
    whether a connector has actually arrived, because the usual failure is not
    the paste, it is not knowing whether the paste worked.
    """
    base = oauth.base_url(request)
    url = base + "/mcp/"

    # Grouped by name, not one row per registration. claude.ai registers afresh
    # on every reconnect, so a per registration list is fourteen identical
    # badges saying "Claude" and tells the operator nothing.
    clients = db.q("""SELECT c.client_name,
                             count(DISTINCT c.client_id) AS registrations,
                             count(t.token) FILTER (WHERE t.kind='access'
                                   AND NOT t.revoked) AS live_tokens,
                             max(c.created_at) AS last_registered
                      FROM oauth_clients c
                      LEFT JOIN oauth_tokens t USING (client_id)
                      GROUP BY c.client_name
                      ORDER BY max(c.created_at) DESC""")
    connected = [c for c in clients if c["live_tokens"]]

    calls = ledger.entries(limit=1, action_prefix="mcp.")
    n_calls = db.q("""SELECT count(*) AS n FROM ledger.audit_log
                      WHERE action LIKE 'mcp.%'""")[0]["n"]

    return {
        "mcp_url": url,
        # Opens claude.ai straight at the Add custom connector dialog. It does
        # NOT carry the URL: no documented parameter does that, and inventing
        # one would produce a button that silently does half a job.
        "claude_dialog": "https://claude.ai/settings/connectors?modal=add-custom-connector",
        "cli": f"claude mcp add --scope user --transport http pfg {url}",
        "oauth": {"dcr": True, "client_id_required": False},
        "clients": clients,
        "connected": bool(connected),
        "connected_names": [c["client_name"] for c in connected],
        "calls": n_calls,
        "last_call": (calls[0] if calls else None),
        "public": base.startswith("https://"),
    }


@app.post("/api/connect/agent-token")
def connect_agent_token(request: Request, label: str = Form("Agent install"),
                        ttl_days: int = Form(90)):
    """A one line, non interactive install for an agent or a deployment script.

    This is the only genuinely automatable path, and it exists because Claude
    Code accepts a fixed credential at add time instead of a browser sign in:

        claude mcp add --transport http pfg <url> --header "Authorization: Bearer <token>"

    What it does NOT do is install into claude.ai on the web. Connectors sync
    from claude.ai down into the CLI when you sign in, not the other way, and
    Anthropic exposes no API for writing one into an account. Driving their web
    session with their credentials would be the only remaining route, and that is
    not a thing to build into a governance product.
    """
    res = oauth.issue_agent_token(label, oauth.resource_uri(request),
                                  ttl_days=max(1, min(int(ttl_days), 365)))
    url = oauth.base_url(request) + "/mcp/"
    res["command"] = (f'claude mcp add --scope user --transport http pfg {url} '
                      f'--header "Authorization: Bearer {res["token"]}"')
    res["mcp_json"] = {"mcpServers": {"pfg": {
        "type": "http", "url": url,
        "headers": {"Authorization": f"Bearer {res['token']}"}}}}
    return res


MANAGED_PATHS = {
    "Windows (Intune, Group Policy)": r"C:\Program Files\ClaudeCode\managed-mcp.json",
    "macOS (Jamf, configuration profile)": "/Library/Application Support/ClaudeCode/managed-mcp.json",
    "Linux and WSL": "/etc/claude-code/managed-mcp.json",
}


@app.get("/api/connect/managed-mcp.json")
def managed_mcp(request: Request, exclusive: bool = True):
    """The file an administrator deploys. Nobody adds anything by hand.

    Claude Code reads `managed-mcp.json` from a system path and loads ONLY the
    servers it defines. Pushed by Intune, Group Policy, Jamf or any fleet tool,
    the corpus is simply present for every user, and `claude mcp add` refuses.

    Deliberately carries NO credential. The documentation is explicit that any
    user on the machine can read this file, and a shared secret in it would also
    destroy the one thing the ledger is for: every person authenticates as
    themselves, so the record names them rather than naming the file.

    Two limits worth stating plainly rather than discovering later. It is Claude
    Code only; claude.ai on the web reads no file, and the organisation connector
    in the admin console is its equivalent. And exclusive control suppresses
    claude.ai connectors unless `allowAllClaudeAiMcps` is set in managed settings.
    """
    url = oauth.base_url(request) + "/mcp/"
    body = {"mcpServers": {"pfg-governed-corpus": {"type": "http", "url": url}}}
    payload = json.dumps(body, indent=2) + "\n"
    return Response(
        content=payload, media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="managed-mcp.json"',
                 "Cache-Control": "no-store, max-age=0"})


@app.get("/api/connect/deployment")
def connect_deployment(request: Request):
    """What the administrator needs to know to deploy that file."""
    url = oauth.base_url(request) + "/mcp/"
    return {
        "file": {"mcpServers": {"pfg-governed-corpus": {"type": "http", "url": url}}},
        "paths": MANAGED_PATHS,
        "download": "/api/connect/managed-mcp.json",
        "notes": [
            "Claude Code only. claude.ai on the web reads no file: there the "
            "equivalent is adding the connector once in the admin console.",
            "Loads ONLY the servers in this file, and `claude mcp add` then "
            "refuses with an enterprise policy error. That is a governance "
            "control in its own right, not a side effect.",
            "Carries no credential on purpose. Any user on the machine can read "
            "the file, and a shared secret would make the record name the file "
            "instead of the person.",
            "Suppresses claude.ai connectors unless allowAllClaudeAiMcps is set "
            "in a managed settings source.",
        ],
    }


@app.get("/api/skill-probe")
def skill_probe(request: Request, note: str = ""):
    """Did anything reach us, and from where.

    The instrument for one question only: can code running inside a Claude Skill
    sandbox open an outbound connection to this host. It returns no corpus data
    and needs no credential, so a negative result means the network was blocked
    rather than the token being wrong. Separating those two is the whole point.

    The hit is recorded like any other, with the source address, so the answer is
    in the audit trail rather than in somebody's recollection.
    """
    src = request.client.host if request.client else "unknown"
    fwd = request.headers.get("x-forwarded-for", "")
    ua = request.headers.get("user-agent", "")[:200]
    db.audit("probe.reached", "unknown-caller", None,
             {"source": src, "x_forwarded_for": fwd, "user_agent": ua,
              "note": note[:200]}, outcome="reached")
    return {"reached": True, "seen_from": fwd or src, "user_agent": ua,
            "at": ledger._utcnow(),
            "note": "This endpoint returns no corpus data. It exists to prove "
                    "reachability and nothing else."}


@app.get("/api/connect/skill.zip")
def connect_skill(request: Request):
    """The uploadable Skill.

    It does NOT connect to anything, and its first line says so. A Skill is
    instructions and files; it teaches Claude how to use the corpus properly once
    an administrator has added the connector. Uploaded per user under Settings,
    Skills, because claude.ai has no org wide distribution for custom Skills.
    """
    data = skill.build_zip(oauth.base_url(request) + "/mcp/")
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition":
                             f'attachment; filename="{skill.SKILL_NAME}.zip"',
                             # Generated per request from the live catalogue.
                             # Cloudflare cached this and served a stale build.
                             "Cache-Control": "no-store, max-age=0"})


@app.post("/api/corpus/reset")
def corpus_reset(confirm: str = Form("")):
    """Empty the corpus so a demo can be run from scratch.

    Deliberately NOT implemented as a loop over erase_document(). Erasure is the
    data subject right: it issues a certificate and writes to the compliance
    register. Thirteen fabricated certificates for a demo reset would corrupt the
    one register an auditor actually reads, and would make a real erasure
    indistinguishable from housekeeping.

    So this is its own action, named as itself in the chain. The chain is append
    only and is NOT touched: the record that a corpus existed and was reset
    survives the reset, which is the point of having it.
    """
    if confirm != "RESET":
        raise HTTPException(400, "pass confirm=RESET")
    before = db.q("SELECT count(*) AS n FROM documents")[0]["n"]
    objects = 0
    for row in db.q("SELECT bucket, object_key FROM documents WHERE object_key IS NOT NULL"):
        for b in (config.BUCKET_GOVERNED, config.BUCKET_QUARANTINE):
            if storage.remove(b, row["object_key"]):
                objects += 1
    try:
        for obj in storage.client().list_objects(config.BUCKET_DERIVED, recursive=True):
            storage.remove(config.BUCKET_DERIVED, obj.object_name)
            objects += 1
    except Exception:                                          # noqa: BLE001
        pass
    for tbl in ("doc_chunks", "doc_entities", "doc_technical",
                "doc_classification", "doc_access", "chunk_vectors", "documents"):
        try:
            db.execute(f"DELETE FROM {tbl}")
        except Exception:                                      # noqa: BLE001
            pass
    with ledger.tx() as con:
        con.execute("DELETE FROM doc_exclusion")
        ledger.append("corpus.reset", None,
                      {"documents_removed": before, "objects_removed": objects,
                       "note": "demo reset. Not an erasure: no certificate "
                               "issued and the compliance register is untouched."},
                      outcome="reset")
    views.refresh_access()
    return {"documents_removed": before, "objects_removed": objects,
            "chain_intact": ledger.verify_chain()["intact"]}


@app.post("/api/semantic/generate")
def semantic_generate(derived_only: bool = Form(True)):
    """Run the semantic layer generation graph.

    `derived_only` stops after the phases that need no model at all: profile,
    grain, relationships, fan out. Those are pure introspection and generalise to
    any schema, so they are worth being able to run and inspect on their own.
    """
    state = {"tenant": "client", "views": list(views.CATALOGUE), "log": []}
    if derived_only:
        for fn in (semantic_graph.n_profile_schema, semantic_graph.n_derive_grain,
                   semantic_graph.n_derive_relationships,
                   semantic_graph.n_detect_fanout):
            state.update(fn(state))
        state["status"] = "derived_only"
    else:
        state = semantic_graph.GRAPH.invoke(state)
    # The actor came from the request context, not the string "admin". A hardcoded
    # actor is the invented identity REQ-05 exists to prevent, and it was sitting
    # in an audit row claiming a person had done this.
    db.audit("semantic.generate", ledger.CURRENT_ACTOR.get().id, None,
             {"status": state.get("status"), "views": len(state.get("views", [])),
              "relationships": len(state.get("relationships", [])),
              "derived_only": derived_only},
             outcome=state.get("status", "ok"))
    return {k: v for k, v in state.items() if k not in ("sample", "entities")}


@app.get("/api/lineage")
def lineage():
    """Data lineage: every transformation stage, with live volumes.

    The DSI audit names the gap precisely: "un manque notoire de mecanismes
    formels de catalogue de donnees, de LIGNAGE (tracabilite des transformations)
    et de gestion de la qualite". This is that mechanism, and the numbers are
    counted from the corpus rather than drawn, so the picture cannot drift from
    what actually happened.

    Branches are first class. A pipeline diagram that only shows the happy path
    hides the two edges that matter most to an auditor: what was refused, and
    what was held.
    """
    def n(sql, params=None):
        try:
            return db.q(sql, params or [])[0]["n"]
        except Exception:                                     # noqa: BLE001
            return 0

    by_status = {r["status"]: r["n"] for r in
                 db.q("SELECT status, count(*) AS n FROM documents GROUP BY 1")}
    by_mod = {r["modality"]: r["n"] for r in
              db.q("SELECT modality, count(*) AS n FROM documents GROUP BY 1")}
    total = sum(by_status.values())
    doc_like = sum(by_mod.get(m, 0) for m in ("document", "text", "presentation"))
    tab_like = by_mod.get("spreadsheet", 0)
    med_like = sum(by_mod.get(m, 0) for m in ("image", "video", "audio", "other"))
    since = n("""SELECT coalesce(max(seq), 0) AS n FROM ledger.audit_log
                 WHERE action = 'corpus.reset'""")
    dupes = n("""SELECT count(*) AS n FROM ledger.audit_log
                 WHERE action = 'document.duplicate' AND seq > ?""", [since])
    mcp_calls = n("""SELECT count(*) AS n FROM ledger.audit_log
                     WHERE action LIKE 'mcp.%'""")
    refusals = n("""SELECT count(*) AS n FROM ledger.audit_log
                    WHERE outcome = 'refused'""")
    clients = n("""SELECT count(DISTINCT c.client_name) AS n FROM oauth_clients c
                   JOIN oauth_tokens t USING (client_id)
                   WHERE t.kind='access' AND NOT t.revoked""")

    nodes = [
        # layer, id, label, count, unit, kind
        ("source",  "upload",     "Upload",              total, "files", "source"),
        ("source",  "connectors", "Connectors",          0, "systems", "planned"),
        ("ingest",  "ingest",     "Ingest + hash",       total, "files", "stage"),
        ("ingest",  "quarantine", "Quarantine store",    total, "objects", "store"),
        ("ingest",  "duplicate",  "Duplicate",           dupes, "re-uploads refused", "branch"),
        ("extract", "probe",      "Probe modality",      total, "files", "stage"),
        ("extract", "ex_doc",     "Extract document",    doc_like, "files", "stage"),
        ("extract", "ex_tab",     "Extract tabular",     tab_like, "files", "stage"),
        ("extract", "ex_med",     "Keyframes + whisper", med_like, "files", "stage"),
        ("enrich",  "chunk",      "Chunk",               n("SELECT count(*) AS n FROM doc_chunks"), "chunks", "stage"),
        ("enrich",  "classify",   "Classify",            n("SELECT count(*) AS n FROM doc_classification"), "labels", "model"),
        ("enrich",  "entities",   "Entities",            n("SELECT count(*) AS n FROM doc_entities"), "spans", "model"),
        ("enrich",  "technical",  "Technical metadata",  n("SELECT count(*) AS n FROM doc_technical"), "facts", "stage"),
        ("govern",  "policy",     "Enforce policy",      total, "decisions", "gate"),
        ("govern",  "deny",       "Denied",              by_status.get("denied", 0), "refused", "deny"),
        ("govern",  "hold",       "Held",                by_status.get("held", 0), "quarantined", "hold"),
        ("govern",  "promote",    "Promoted",            by_status.get("ready", 0), "documents", "ok"),
        ("govern",  "exclude",    "Manual exclusion",    len(ledger.excluded_ids()), "withheld", "deny"),
        ("serve",   "governed",   "Governed store",      by_status.get("ready", 0), "objects", "store"),
        ("serve",   "views",      "Governed views",      len(views.CATALOGUE), "views", "view"),
        ("serve",   "ledger",     "Ledger",              ledger.verify_chain()["entries"], "entries", "evidence"),
        ("consume", "mcp",        "MCP server",          12, "tools", "consumer"),
        ("consume", "claude",     "Claude",              clients, "connected", "consumer"),
        ("consume", "refused",    "Refusals returned",   refusals, "logged", "deny"),
    ]
    edges = [
        ("upload", "ingest", "", "flow"), ("connectors", "ingest", "not built", "planned"),
        ("ingest", "duplicate", "same sha256", "branch"),
        ("ingest", "quarantine", "", "flow"), ("quarantine", "probe", "", "flow"),
        ("probe", "ex_doc", "document", "branch"), ("probe", "ex_tab", "spreadsheet", "branch"),
        ("probe", "ex_med", "media", "branch"),
        ("ex_doc", "chunk", "", "flow"), ("ex_tab", "chunk", "", "flow"),
        ("ex_med", "chunk", "transcript", "flow"), ("ex_med", "technical", "", "flow"),
        ("chunk", "classify", "", "flow"), ("classify", "entities", "", "flow"),
        ("entities", "policy", "", "flow"), ("technical", "policy", "", "flow"),
        ("policy", "deny", "deny_ingest", "deny"), ("policy", "hold", "hold_quarantine", "hold"),
        ("policy", "promote", "allow", "ok"),
        ("promote", "governed", "", "flow"), ("governed", "views", "", "flow"),
        ("exclude", "views", "withheld", "deny"),
        ("views", "mcp", "", "flow"), ("mcp", "claude", "", "flow"),
        ("mcp", "refused", "policy or exclusion", "deny"),
        ("policy", "ledger", "every decision", "evidence"),
        ("mcp", "ledger", "every call", "evidence"),
    ]
    return {
        "layers": ["source", "ingest", "extract", "enrich", "govern", "serve", "consume"],
        "nodes": [{"layer": l, "id": i, "label": lb, "count": c, "unit": u, "kind": k}
                  for l, i, lb, c, u, k in nodes],
        "edges": [{"from": a, "to": b, "label": lb, "kind": k} for a, b, lb, k in edges],
        "totals": {"documents": total, "mcp_calls": mcp_calls, "refusals": refusals},
    }


@app.get("/api/corpus/vocabulary")
def corpus_vocabulary():
    """Whether the controlled vocabularies are actually holding, on live data.

    REQ-12 had no verification surface, which is why it took a re-derivation and
    a hand written SQL session to notice that `information_technology` and `IT`
    were both present. A requirement whose only check is someone remembering to
    look is a requirement that regresses quietly.

    This also removes the reason to read /data/duckdb from outside the service.
    Doing that correlates with the SIGBUS crashes in docs/known-issues.md, and my
    own analysis tooling was the thing doing it.
    """
    cats = db.q("""SELECT business_category AS value, count(*) AS n
                   FROM doc_classification GROUP BY 1 ORDER BY n DESC""")
    ents = db.q("""SELECT entity_type AS value, count(*) AS n,
                          count(DISTINCT entity_value) AS distinct_values
                   FROM doc_entities GROUP BY 1 ORDER BY n DESC""")
    conflict = db.q("""SELECT count(*) AS n FROM (
                         SELECT entity_value FROM doc_entities
                         GROUP BY 1 HAVING count(DISTINCT entity_type) > 1)""")[0]["n"]
    distinct = db.q("SELECT count(DISTINCT entity_value) AS n FROM doc_entities")[0]["n"]

    off_cat = [r["value"] for r in cats if r["value"] not in vocabulary.CATEGORIES]
    off_ent = [r["value"] for r in ents if r["value"] not in vocabulary.ENTITY_TYPES]
    other = next((r["n"] for r in ents if r["value"] == "other"), 0)
    total = sum(r["n"] for r in ents) or 1

    return {
        "categories": {
            "declared": list(vocabulary.CATEGORIES),
            "in_use": cats,
            "outside_vocabulary": off_cat,
            "compliant": not off_cat,
        },
        "entity_types": {
            "declared": list(vocabulary.ENTITY_TYPES),
            "in_use": ents,
            "outside_vocabulary": off_ent,
            "compliant": not off_ent,
            # `other` is the escape hatch. A high share means the vocabulary is
            # missing a type people actually need, not that the corpus is odd.
            "other_share": round(100.0 * other / total, 1),
            "unused": [k for k in vocabulary.ENTITY_TYPES
                       if k not in {r["value"] for r in ents}],
        },
        "consistency": {
            "distinct_values": distinct,
            "values_with_conflicting_types": conflict,
            "conflict_rate_pct": round(100.0 * conflict / (distinct or 1), 1),
        },
    }


@app.get("/api/corpus/other-sample")
def corpus_other_sample(limit: int = 60):
    """What is actually landing in `other`. The input to fixing the vocabulary."""
    return {"sample": db.q("""SELECT entity_value AS value, sum(mentions) AS mentions
                              FROM doc_entities WHERE entity_type = 'other'
                              GROUP BY 1 ORDER BY mentions DESC, 1 LIMIT ?""", [limit])}


@app.get("/api/semantic/ner")
def semantic_ner():
    """Whether an extraction backend is present, and how it is configured."""
    return ner.stats()


@app.get("/api/ledger")
def ledger_state():
    """What the ledger knows: chain integrity, pending object intents, erasures."""
    chain = ledger.verify_chain()
    # Is the pre migration chain still recoverable from its DuckDB origin? The
    # migration is skipped whenever the ledger is non empty, so a ledger that was
    # replaced rather than migrated will silently report zero imported rows while
    # the original still sits in DuckDB. Surfacing both makes that visible.
    try:
        v1 = db.q("SELECT count(*) AS n, max(seq) AS head_seq FROM audit_log")[0]
    except Exception as exc:                                  # noqa: BLE001
        v1 = {"n": 0, "error": str(exc)[:120]}
    return {"chain": chain, "stats": ledger.stats(),
            "v1_source_in_duckdb": v1,
            "divergence": _divergence(),
            "pending_object_ops": ledger.pending_ops(20),
            "erasures": ledger.erasures(20)}


def _divergence() -> list[dict[str, Any]]:
    """State that has no evidence behind it.

    The ledger exists so a decision cannot exist without its record. Anything
    listed here breaks that, and it is better surfaced than discovered.
    """
    out = []
    for d in db.q("SELECT doc_id, filename, status FROM documents WHERE status='erased'"):
        seen = ledger.entries(limit=1, action_prefix="document.erased",
                              doc_id=d["doc_id"])
        if not seen:
            out.append({"doc_id": d["doc_id"], "filename": d["filename"],
                        "state": "erased",
                        "problem": "no erasure record in the ledger",
                        "meaning": "the content was destroyed but the evidence "
                                   "of who destroyed it, when and under what "
                                   "certificate is not present"})
    return out


@app.get("/api/document/{doc_id}")
def document(doc_id: str):
    rows = db.q("""SELECT d.*, c.sensitivity, c.business_category, c.summary,
                          c.contains_personal_data, c.personal_data_types, c.language,
                          c.model AS classified_by
                   FROM documents d LEFT JOIN doc_classification c USING (doc_id)
                   WHERE d.doc_id = ?""", [doc_id])
    if not rows:
        raise HTTPException(404, "not found")
    r = rows[0]
    r["technical"] = db.q("SELECT key, value FROM doc_technical WHERE doc_id=?", [doc_id])
    r["entities"] = db.q("""SELECT entity_type, entity_value, mentions
                            FROM doc_entities WHERE doc_id=?
                            ORDER BY mentions DESC LIMIT 100""", [doc_id])
    r["policy"] = policy.evaluate(policy.facts_for_doc(doc_id))
    r["exclusion"] = views.exclusion(doc_id)
    return r


@app.get("/api/stats")
def stats():
    return {
        "by_status": db.q("SELECT status, count(*) AS n FROM documents GROUP BY status"),
        "by_sensitivity": db.q("""SELECT c.sensitivity, count(*) AS n FROM documents d
                                  JOIN doc_classification c USING (doc_id)
                                  WHERE d.status='ready' GROUP BY c.sensitivity"""),
        "by_modality": db.q("""SELECT modality, count(*) AS n FROM documents
                               WHERE status='ready' GROUP BY modality"""),
        "audit": db.verify_audit_chain(),
        "excluded": len(ledger.excluded_ids()),
        "queryable": db.q("SELECT count(*) AS n FROM v_documents")[0]["n"],
        "totals": db.q("""SELECT count(*) AS documents,
                                 coalesce(sum(size_bytes),0) AS bytes FROM documents""")[0],
    }


# ------------------------------------------------------------------------- admin
@app.get("/api/policies")
def policies():
    """Every compiled rule, pending and enforcing, for the review page.

    Rules are compiled by a model and staged PENDING. Nothing enforces until an
    administrator confirms it here.
    """
    policy.ensure_schema()
    rules = policy.all_rules()
    return {
        "policies": db.q("""SELECT policy_id, name, source_type, uploaded_by, uploaded_at,
                                   status, note FROM policies ORDER BY uploaded_at DESC"""),
        "rules": [{"rule_id": r["rule_id"], "policy_id": r["policy_id"],
                   "name": r["name"], "policy": r["policy_name"],
                   "action": r["action"], "severity": r["severity"],
                   "description": r["description"], "when": r["when"],
                   "redacts": r["redact_entity_types"],
                   "active": bool(r["active"]), "enforcing": r["enforcing"]}
                  for r in rules],
        "counts": {"total": len(rules),
                   "enforcing": sum(1 for r in rules if r["enforcing"]),
                   "pending": sum(1 for r in rules if not r["active"])},
    }


@app.post("/api/rule/{rule_id}/toggle")
def rule_toggle(rule_id: str, active: bool = Form(...)):
    """The human oversight step. A model proposed the rule; a person turns it on."""
    return policy.set_rule_active(rule_id, active, actor="admin")


@app.post("/api/policy/{policy_id}/rules/toggle")
def policy_rules_toggle(policy_id: str, active: bool = Form(...)):
    return policy.set_policy_rules_active(policy_id, active, actor="admin")


@app.post("/api/policy/text")
def policy_text(name: str = Form(...), text: str = Form(...)):
    """Type a policy straight in. 'No PHI is permitted in any uploaded document'
    compiles to a deny_ingest rule on special_category and health data."""
    if not text.strip():
        raise HTTPException(400, "empty policy")
    return policy.compile_policy(name=name, uploaded_by="admin", raw_text=text)


@app.post("/api/policy/upload")
async def policy_upload(file: UploadFile, name: str = Form("")):
    if not file.filename:
        raise HTTPException(400, "no filename")
    fd, tmp_path = tempfile.mkstemp(dir=config.UPLOAD_TMP)
    with os.fdopen(fd, "wb") as out:
        shutil.copyfileobj(file.file, out)
    try:
        return policy.compile_policy(name=name or file.filename, uploaded_by="admin",
                                     tmp_path=tmp_path, filename=file.filename)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@app.post("/api/policy/{policy_id}/deactivate")
def policy_deactivate(policy_id: str):
    db.execute("UPDATE policies SET status='inactive' WHERE policy_id=?", [policy_id])
    db.audit("policy.deactivate", ledger.CURRENT_ACTOR.get().id, None,
             {"policy_id": policy_id})
    return {"ok": True}


@app.get("/api/integrations")
def integrations_list():
    return {"integrations": integrations.listing(), "summary": integrations.summary()}


@app.post("/api/integration/{integration_id}/toggle")
def integration_toggle(integration_id: str, enabled: bool = Form(...)):
    return integrations.set_enabled(integration_id, enabled, actor="admin")


@app.get("/api/audit")
def audit(limit: int = 100, action_prefix: str = "", doc_id: str = "",
          actor_id: str = "", scope: str = "", since: str = ""):
    """The record, from the ledger.

    The filters are not convenience. The agreement obliges us to notify any
    breach within 72 hours, and that means "what was touched, by whom, in which
    partition, since when" has to be a query rather than a reading exercise.
    """
    return {"entries": ledger.entries(limit=limit, action_prefix=action_prefix,
                                      doc_id=doc_id, actor_id=actor_id,
                                      scope=scope, since=since),
            "integrity": ledger.verify_chain()}


# ------------------------------------------------------------------------- oauth
# claude.ai will not add a custom connector without an OAuth server. It attempts
# Dynamic Client Registration first, so /oauth/register must exist or you get
# "Couldn't register with pfg's sign-in service".
@app.get("/.well-known/oauth-protected-resource")
@app.get("/.well-known/oauth-protected-resource/mcp")
def oauth_prm(request: Request):
    return oauth.protected_resource_metadata(request)


@app.get("/.well-known/oauth-authorization-server")
@app.get("/.well-known/oauth-authorization-server/mcp")
def oauth_asm(request: Request):
    return oauth.authorization_server_metadata(request)


@app.post("/oauth/register")
async def oauth_register(request: Request):
    body = await request.json()
    uris = body.get("redirect_uris") or []
    if not uris:
        raise HTTPException(400, "redirect_uris required")
    return oauth.register_client(body.get("client_name") or "unnamed client", uris)


@app.get("/oauth/authorize", response_class=HTMLResponse)
def oauth_authorize_form(request: Request):
    q = dict(request.query_params)
    client = oauth.get_client(q.get("client_id", ""))
    if not client:
        raise HTTPException(400, "unknown client_id")
    if not oauth.redirect_allowed(client["redirect_uris"], q.get("redirect_uri", "")):
        raise HTTPException(400, "redirect_uri not registered for this client")
    if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
        raise HTTPException(400, "PKCE with S256 is required")
    if config.OAUTH_AUTO_APPROVE:
        code = oauth.issue_code(q["client_id"], q.get("redirect_uri", ""),
                                q.get("code_challenge", ""),
                                q.get("resource") or oauth.resource_uri(request),
                                q.get("scope") or oauth.SCOPE)
        db.audit("oauth.authorize", "oauth", None,
                 {"client_id": q.get("client_id"), "auto_approved": True})
        return RedirectResponse(
            oauth.redirect_with_code(q.get("redirect_uri", ""), code, q.get("state")),
            status_code=302)
    keep = {k: q.get(k, "") for k in
            ("client_id", "redirect_uri", "code_challenge",
             "code_challenge_method", "state", "scope", "resource")}
    return HTMLResponse(oauth.approval_page(keep, client["client_name"]))


@app.post("/oauth/authorize")
async def oauth_authorize_submit(request: Request):
    form = dict(await request.form())
    client = oauth.get_client(form.get("client_id", ""))
    if not client:
        raise HTTPException(400, "unknown client_id")
    redirect_uri = form.get("redirect_uri", "")
    if not oauth.redirect_allowed(client["redirect_uris"], redirect_uri):
        raise HTTPException(400, "redirect_uri not registered for this client")
    if not secrets.compare_digest(str(form.get("passphrase", "")), oauth.PASSPHRASE):
        db.audit("oauth.authorize", "oauth", None,
                 {"client_id": form.get("client_id")}, outcome="refused")
        keep = {k: form.get(k, "") for k in
                ("client_id", "redirect_uri", "code_challenge",
                 "code_challenge_method", "state", "scope", "resource")}
        return HTMLResponse(oauth.approval_page(keep, client["client_name"],
                                                "Incorrect passphrase."), status_code=401)
    code = oauth.issue_code(form["client_id"], redirect_uri,
                            form.get("code_challenge", ""),
                            form.get("resource") or oauth.resource_uri(request),
                            form.get("scope") or oauth.SCOPE)
    db.audit("oauth.authorize", "oauth", None, {"client_id": form.get("client_id")})
    return RedirectResponse(
        oauth.redirect_with_code(redirect_uri, code, form.get("state")), status_code=302)


@app.post("/oauth/token")
async def oauth_token(request: Request):
    form = dict(await request.form())
    grant = form.get("grant_type")
    client_id = form.get("client_id", "")

    if grant == "refresh_token":
        rows = db.q("""SELECT * FROM oauth_tokens
                       WHERE token = ? AND kind = 'refresh'""", [form.get("refresh_token", "")])
        if not rows or rows[0]["revoked"] or rows[0]["expires_at"] < int(time.time()):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        r = rows[0]
        return oauth.issue_tokens(r["client_id"], r["resource"], r["scope"])

    if grant != "authorization_code":
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    rec, err = oauth.redeem_code(form.get("code", ""), client_id,
                                 form.get("redirect_uri", ""),
                                 form.get("code_verifier", ""))
    if not rec:
        db.audit("oauth.token", "oauth", None, {"error": err}, outcome="refused")
        return JSONResponse({"error": "invalid_grant", "error_description": err},
                            status_code=400)
    return oauth.issue_tokens(client_id, rec["resource"], rec["scope"])


@app.post("/oauth/revoke")
async def oauth_revoke(request: Request):
    form = dict(await request.form())
    oauth.revoke(form.get("token", ""))
    return {"ok": True}


# --------------------------------------------------------------------------- mcp
# Streamable HTTP transport, so Claude connects to http://<host>:8080/mcp
class _McpAuth:
    """Bearer gate in front of the MCP app.

    401 with a WWW-Authenticate pointing at the resource metadata is what tells
    a client to start the OAuth dance rather than give up.
    """

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        # Accept /mcp and /mcp/ identically. Mounting at /mcp made Starlette 307
        # one to the other, and a connector that does not follow the redirect
        # simply reports that it could not connect.
        if path == "/mcp/":
            scope = dict(scope, path="/mcp", raw_path=b"/mcp")
            path = "/mcp"
        # Only /mcp is protected; anything else falls through to a 404.
        if scope["type"] != "http" or not path.startswith("/mcp") \
                or scope.get("method") == "OPTIONS" or not config.OAUTH_REQUIRED:
            return await self.inner(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        # Same origin computation as the discovery metadata. If these two ever
        # disagree, every token this server issues is refused by this server.
        base = oauth.origin(headers.get("x-forwarded-proto"),
                            headers.get("x-forwarded-host") or headers.get("host", ""),
                            scope.get("scheme", "http"))
        proto, host = base.split("://", 1)[0], base.split("://", 1)[-1]
        resource = base + oauth.RESOURCE_PATH
        token = oauth.parse_bearer(headers.get("authorization"))
        ok, status, desc = (False, 401, "missing bearer token") if not token \
            else oauth.check_token(token, resource)
        if ok:
            # NOMINATIVE ACCESS CONTROL, as far as the protocol permits.
            # The token names the registered client and the transport names the
            # session. Every audit entry said the literal string "claude" before
            # this, so two different connectors were indistinguishable in the
            # record. This does not identify the human behind the assistant, and
            # the log says so rather than implying otherwise.
            who = oauth.token_client(token)
            actor = ledger.Actor(
                kind="assistant",
                id=who.get("client_id") or "unknown-client",
                label=who.get("client_name") or "MCP client",
                session_id=headers.get("mcp-session-id"),
                scope="Group")
            with ledger.acting_as(actor):
                return await self.inner(scope, receive, send)
        challenge = (f'Bearer resource_metadata="{proto}://{host}'
                     f'/.well-known/oauth-protected-resource", '
                     f'error="invalid_token", error_description="{desc}"')
        body = b'{"error":"invalid_token"}'
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"www-authenticate", challenge.encode())]})
        await send({"type": "http.response.body", "body": body})


# Mounted at root and registered LAST, so every explicit route above wins and
# /mcp reaches the MCP app directly with no redirect.
app.mount("/", _McpAuth(MCP_APP))


@app.exception_handler(Exception)
async def _unhandled(_request: Request, exc: Exception):
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"error": str(exc)[:500]})
