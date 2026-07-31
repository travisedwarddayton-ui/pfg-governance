"""FastAPI: the UI, the upload API, the admin policy console, and the MCP
endpoint, all in one process so the whole thing is a single container."""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, db, embed, graph, integrations, llm, policy, storage, views
from .mcp_server import mcp

HERE = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))

# The MCP streamable HTTP app owns a session manager that must be started by a
# lifespan. A sub-app mounted into FastAPI does NOT get its lifespan run, which
# fails at handshake with "Task group is not initialized". So we build it here
# and drive its lifespan from the parent.
MCP_APP = mcp.streamable_http_app(streamable_http_path="/")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs(config.UPLOAD_TMP, exist_ok=True)
    storage.wait_ready()
    storage.ensure_buckets()
    db.connect()
    policy.ensure_schema()
    views.ensure()
    views.refresh_access()
    embed.ensure_schema()
    integrations.ensure_schema()
    db.audit("service.start", "system", None, {"version": "0.1.0"})
    async with MCP_APP.router.lifespan_context(MCP_APP):
        yield


app = FastAPI(title="PFG AI Governance", version="0.1.0", lifespan=lifespan)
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


@app.get("/api/job/{job_id}")
def job(job_id: str):
    with _JOBS_LOCK:
        return _JOBS.get(job_id, {"state": "unknown"})


# --------------------------------------------------------------------- documents
@app.get("/api/documents")
def documents(limit: int = 200):
    return {"documents": db.q(
        """SELECT d.doc_id, d.filename, d.modality, d.brand, d.size_bytes, d.status,
                  d.uploaded_at, d.error,
                  c.sensitivity, c.business_category, c.contains_personal_data, c.summary
           FROM documents d LEFT JOIN doc_classification c USING (doc_id)
           ORDER BY d.uploaded_at DESC LIMIT ?""", [limit])}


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
    db.audit("policy.deactivate", "admin", None, {"policy_id": policy_id})
    return {"ok": True}


@app.get("/api/integrations")
def integrations_list():
    return {"integrations": integrations.listing(), "summary": integrations.summary()}


@app.post("/api/integration/{integration_id}/toggle")
def integration_toggle(integration_id: str, enabled: bool = Form(...)):
    return integrations.set_enabled(integration_id, enabled, actor="admin")


@app.get("/api/audit")
def audit(limit: int = 100):
    return {"entries": db.q("""SELECT seq, ts, actor, action, doc_id, detail, outcome, hash
                               FROM audit_log ORDER BY seq DESC LIMIT ?""", [limit]),
            "integrity": db.verify_audit_chain()}


# --------------------------------------------------------------------------- mcp
# Streamable HTTP transport, so Claude connects to http://<host>:8080/mcp
app.mount("/mcp", MCP_APP)


@app.exception_handler(Exception)
async def _unhandled(_request: Request, exc: Exception):
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"error": str(exc)[:500]})
