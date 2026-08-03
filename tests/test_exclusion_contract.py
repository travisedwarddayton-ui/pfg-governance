"""Verify the manual exclusion contract against the running container.

Exercises the REAL MCP surface over OAuth, not just the internal API, because the
whole point of the control is what Claude can reach.
"""
import base64, hashlib, json, re, secrets, sys, urllib.parse
import urllib.request as U

BASE = "http://localhost:8123"


def _operator_token():
    """Log in the way an operator would, reading the generated credential out of
    the service log on first boot.

    Added when REQ-20 landed: this suite drives exclude and erase, which are
    exactly the actions that now require a named operator. A governance test that
    could still mutate anonymously would mean the control was not real.
    """
    import subprocess
    out = subprocess.run(["sudo", "docker", "logs", "pfg-governance"],
                         capture_output=True, text=True)
    pw = ""
    for line in reversed((out.stdout + out.stderr).splitlines()):
        if "CONSOLE OPERATOR" in line and "admin /" in line:
            pw = line.split("admin /")[-1].strip()
            break
    if not pw:
        return ""
    req = U.Request(BASE + "/api/login", method="POST",
                    data=json.dumps({"name": "admin", "password": pw}).encode(),
                    headers={"Content-Type": "application/json"})
    try:
        with U.urlopen(req, timeout=20) as r:
            return json.loads(r.read()).get("token", "")
    except Exception:                                    # noqa: BLE001
        return ""


TOKEN = _operator_token()


def http(method, path, data=None, headers=None, form=None, allow_redirect=True):
    url = path if path.startswith("http") else BASE + path
    body = None
    h = dict(headers or {})
    if TOKEN and "Authorization" not in h:
        h["Authorization"] = f"Bearer {TOKEN}"
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    elif data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = U.Request(url, data=body, headers=h, method=method)
    op = U.build_opener() if allow_redirect else U.build_opener(NoRedirect)
    try:
        r = op.open(req, timeout=30)
        return r.status, r.read().decode(), dict(r.headers)
    except U.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


class NoRedirect(U.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


# ------------------------------------------------------------------ OAuth dance
def get_token():
    # Discover the resource URI rather than assuming it. The server binds tokens
    # to the value it advertises, and guessing produced a correct 401.
    _, meta, _ = http("GET", "/.well-known/oauth-protected-resource")
    resource = json.loads(meta)["resource"]
    _, body, _ = http("POST", "/oauth/register", data={
        "client_name": "exclusion-test",
        "redirect_uris": ["http://localhost/cb"]})
    cid = json.loads(body)["client_id"]
    verifier = secrets.token_urlsafe(48)
    chal = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    q = urllib.parse.urlencode({
        "response_type": "code", "client_id": cid,
        "redirect_uri": "http://localhost/cb", "code_challenge": chal,
        "code_challenge_method": "S256", "resource": resource,
        "scope": "pfg:read", "state": "xyz"})
    st, body, hdr = http("GET", "/oauth/authorize?" + q, allow_redirect=False)
    loc = hdr.get("Location") or hdr.get("location") or ""
    code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query).get("code", [None])[0]
    if not code:                       # approval page instead of auto-approve
        raise SystemExit(f"no auto-approve; status {st} body {body[:200]}")
    st, body, _ = http("POST", "/oauth/token", form={
        "grant_type": "authorization_code", "code": code, "client_id": cid,
        "redirect_uri": "http://localhost/cb", "code_verifier": verifier,
        "resource": resource})
    return json.loads(body)["access_token"]


# -------------------------------------------------------------------- MCP client
class Mcp:
    def __init__(self, token):
        self.h = {"Authorization": f"Bearer {token}",
                  "Accept": "application/json, text/event-stream"}
        self.sid = None
        self._rpc("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"}})
        self._rpc("notifications/initialized", None, notify=True)

    def _rpc(self, method, params, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            msg["id"] = secrets.randbelow(10**6)
        h = dict(self.h)
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        st, body, hdr = http("POST", "/mcp", data=msg, headers=h)
        sid = hdr.get("Mcp-Session-Id") or hdr.get("mcp-session-id")
        if sid:
            self.sid = sid
        if notify:
            return None
        for line in body.splitlines():
            if line.startswith("data: "):
                return json.loads(line[6:])
        return json.loads(body) if body.strip() else None

    def call(self, tool, **args):
        r = self._rpc("tools/call", {"name": tool, "arguments": args})
        content = (r or {}).get("result", {}).get("structuredContent")
        if content is None:
            blocks = (r or {}).get("result", {}).get("content", [])
            for b in blocks:
                if b.get("type") == "text":
                    try:
                        return json.loads(b["text"])
                    except Exception:
                        return b["text"]
            return r
        return content


def api_docs():
    _, b, _ = http("GET", "/api/documents")
    return json.loads(b)["documents"]


def set_excluded(doc_id, excluded, reason=""):
    st, b, _ = http("POST", f"/api/document/{doc_id}/exclude",
                    form={"excluded": str(excluded).lower(), "reason": reason})
    return st, json.loads(b) if b.strip().startswith("{") else b


FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" +
          ("" if ok else f"  (expected {want!r})"))
    if not ok:
        FAILS.append(label)


# ------------------------------------------------------------------------- test
tok = get_token()
m = Mcp(tok)

docs = api_docs()
target = next(d for d in docs if d["status"] == "ready" and not d["excluded"])
tid, tname = target["doc_id"], target["filename"]
denied = next((d for d in docs if d["status"] == "denied"), None)

print(f"\ntarget: {tname}  {tid[:8]}")
print(f"denied doc: {denied['filename'] if denied else 'none'} "
      f"(excluded={denied['excluded'] if denied else '-'})\n")

# ---- baseline
before = m.call("corpus_statistics")["data"]
base_q = m.call("query_corpus",
                sql=f"SELECT count(*) n FROM v_documents WHERE doc_id='{tid}'")
print("BASELINE")
check("visible in v_documents", base_q["data"]["rows"][0]["n"], 1)
check("list_documents sees it",
      any(r["doc_id"] == tid for r in m.call("list_documents", limit=200)["data"]), True)
txt = m.call("get_document_text", doc_id=tid)["data"]
check("get_document_text not refused", txt.get("refused", False), False)

# ---- exclude
print("\nEXCLUDE")
st, res = set_excluded(tid, True, "commercially sensitive, board only")
check("api status", st, 200)
check("api reports excluded", res["excluded"], True)

for view, col in [("v_documents", "doc_id"), ("v_content", "doc_id"),
                  ("v_entities", "doc_id"), ("v_technical", "doc_id")]:
    r = m.call("query_corpus", sql=f"SELECT count(*) n FROM {view} WHERE {col}='{tid}'")
    check(f"gone from {view}", r["data"]["rows"][0]["n"], 0)

g = m.call("query_corpus",
           sql=f"SELECT manually_excluded, excluded_by, exclusion_reason "
               f"FROM v_governance WHERE doc_id='{tid}'")["data"]["rows"]
check("v_governance still has the row", len(g), 1)
check("v_governance flags it", g[0]["manually_excluded"], True)
near2 = "console" in str(g[0]["excluded_by"]); check("v_governance names the actor", near2, True)
check("v_governance keeps the reason", g[0]["exclusion_reason"],
      "commercially sensitive, board only")

check("list_documents hides it",
      any(r["doc_id"] == tid for r in m.call("list_documents", limit=200)["data"]), False)
check("search_documents hides it",
      any(r["doc_id"] == tid for r in
          m.call("search_documents", query=tname.split("-")[0])["data"]), False)
check("get_document_text refuses",
      m.call("get_document_text", doc_id=tid)["data"].get("refused"), True)
check("get_document_summary refuses",
      m.call("get_document_summary", doc_id=tid)["data"].get("refused"), True)
check("get_entities refuses",
      m.call("get_entities", doc_id=tid)["data"].get("refused"), True)

after = m.call("corpus_statistics")["data"]
check("corpus_statistics reports the withholding",
      after["withheld_by_administrator"] > before["withheld_by_administrator"], True)
rep = m.call("governance_report")["data"]
check("governance_report names it",
      any(r["doc_id"] == tid for r in rep["documents_excluded_by_administrator"]), True)

# ---- purpose recording
print("\nPURPOSE (model attested)")
m.call("query_corpus", sql="SELECT count(*) n FROM v_documents",
       purpose="checking how many marketing assets the AI can reach")
tr = m.call("audit_trail", limit=8)["data"]["entries"]
hit = next((e for e in tr if "stated_purpose_model_attested" in (e["detail"] or "")), None)
check("purpose lands in the audit log", hit is not None, True)
if hit:
    d = json.loads(hit["detail"])
    check("recorded verbatim", d["stated_purpose_model_attested"],
          "checking how many marketing assets the AI can reach")
    check("not mislabelled as the prompt", "prompt" in hit["detail"].lower(), False)

# ---- include again
print("\nINCLUDE")
st, res = set_excluded(tid, False)
check("api reports included", res["excluded"], False)
check("queryable again", res["queryable"], True)
r = m.call("query_corpus", sql=f"SELECT count(*) n FROM v_documents WHERE doc_id='{tid}'")
check("back in v_documents", r["data"]["rows"][0]["n"], 1)
check("get_document_text works again",
      m.call("get_document_text", doc_id=tid)["data"].get("refused", False), False)

# ---- the one way property
if denied:
    print("\nONE WAY: include must not override policy")
    st, res = set_excluded(denied["doc_id"], False)
    check("include accepted", st, 200)
    check("but NOT queryable", res["queryable"], False)
    r = m.call("query_corpus",
               sql=f"SELECT count(*) n FROM v_documents WHERE doc_id='{denied['doc_id']}'")
    check("still absent from v_documents", r["data"]["rows"][0]["n"], 0)
    check("get_document_text still refuses",
          "not queryable" in str(m.call("get_document_text",
                                        doc_id=denied["doc_id"])["data"]), True)

# ---- audit chain intact after all of it
print("\nAUDIT")
check("chain intact", m.call("audit_trail", limit=1)["data"]["integrity"]["intact"], True)

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
sys.exit(1 if FAILS else 0)
