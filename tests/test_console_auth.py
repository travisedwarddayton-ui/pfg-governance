#!/usr/bin/env python3
"""REQ-20: a person changing governance state has to say who they are.

Runs against the live service, because the thing being tested is middleware
ordering and HTTP behaviour, and a unit test of `check()` would have passed
while the guard ran before any actor existed and journalled every refusal
against "system".

    python3 tests/test_console_auth.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8123"
UA = {"User-Agent": "pfg-auth-test/1.0"}
PASS, FAIL = [], []


def ck(name: str, ok: bool, got: object = "") -> None:
    (PASS if ok else FAIL).append(name)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   got: {got!r}" if not ok else ""))


def call(method: str, path: str, body: dict | None = None,
         token: str | None = None) -> tuple[int, dict]:
    headers = dict(UA)
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        BASE + path, method=method, headers=headers,
        data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:                                # noqa: BLE001
            return e.code, {}


def bootstrap_password() -> str:
    """Read the generated operator out of the service log, the way an operator
    would on first boot."""
    out = subprocess.run(["sudo", "docker", "logs", "pfg-governance"],
                         capture_output=True, text=True)
    for line in reversed((out.stdout + out.stderr).splitlines()):
        if "CONSOLE OPERATOR" in line and "admin /" in line:
            return line.split("admin /")[-1].strip()
    return ""


print("\n--- the console knows it is unauthenticated ---")
code, who = call("GET", "/api/whoami")
ck("whoami answers", code == 200, code)
ck("auth is enabled", who.get("auth_enabled") is True, who)
ck("nobody is authenticated yet", who.get("authenticated") is False, who)
ck("and cannot mutate", who.get("can_mutate") is False, who)
ck("at least one operator is configured", who.get("operators_configured", 0) >= 1, who)

print("\n--- reads stay open, because the requirement is about acting ---")
for path in ("/api/documents", "/api/stats", "/api/policies", "/api/lineage",
             "/api/corpus/vocabulary"):
    code, _ = call("GET", path)
    ck(f"GET {path}", code == 200, code)

print("\n--- every mutation is refused while anonymous ---")
code, docs = call("GET", "/api/documents")
doc_id = (docs.get("documents") or [{}])[0].get("doc_id", "none")
MUTATIONS = [
    ("POST", "/api/corpus/rederive?dry_run=true"),
    ("POST", "/api/corpus/reset"),
    ("POST", "/api/policy/text"),
    ("POST", f"/api/document/{doc_id}/exclude"),
    ("POST", f"/api/document/{doc_id}/erase"),
]
for method, path in MUTATIONS:
    code, body = call(method, path, body={})
    ck(f"{method} {path.split('?')[0]}", code == 401, code)
ck("the refusal explains what to do",
   "login" in json.dumps(call("POST", "/api/corpus/reset", body={})[1]).lower())

print("\n--- a POST is not automatically a mutation ---")
# /api/semantic/generate is a POST and was guarded on that basis alone, which
# broke the Semantic tab for every anonymous reader. semantic_graph.py contains
# no write of any kind; the endpoint's only side effect is its own audit row.
# What an endpoint TOUCHES decides whether it is a mutation, not its verb.
code, sem = call("POST", "/api/semantic/generate", body={})
ck("schema introspection is readable while anonymous", code == 200, code)
ck("and it really did run", bool(sem.get("status") or sem.get("views")), list(sem)[:5])

print("\n--- a wrong credential does not get in ---")
ck("blank password refused", call("POST", "/api/login", {"name": "admin", "password": ""})[0] == 401)
ck("wrong password refused",
   call("POST", "/api/login", {"name": "admin", "password": "not-it"})[0] == 401)
ck("unknown operator refused",
   call("POST", "/api/login", {"name": "nobody", "password": "x"})[0] == 401)

print("\n--- a forged or expired token does not get in ---")
for bad in ("admin:99999999999:deadbeef", "admin:0:", "", "garbage",
            "admin:1:" + "0" * 64):
    code, _ = call("POST", "/api/corpus/rederive?dry_run=true", body={}, token=bad)
    ck(f"forged token {bad[:22]!r} refused", code == 401, code)

print("\n--- the real credential works ---")
pw = bootstrap_password()
ck("the generated operator is printed at startup", bool(pw))
code, session = call("POST", "/api/login", {"name": "admin", "password": pw})
ck("login succeeds", code == 200, code)
token = session.get("token", "")
ck("a token is issued", bool(token))
ck("the token names the operator", token.startswith("admin:"), token[:20])
code, who = call("GET", "/api/whoami", token=token)
ck("whoami now names the operator", who.get("operator") == "admin", who)
ck("and permits mutation", who.get("can_mutate") is True, who)
code, _ = call("POST", "/api/corpus/rederive?dry_run=true", body={}, token=token)
ck("an authenticated mutation is accepted", code == 200, code)

print("\n--- the attempt is on the record, and attributable ---")
# This is the assertion that would have caught the middleware ordering bug. The
# guard was registered after the actor context, so Starlette ran it FIRST, before
# any actor existed, and every refusal was journalled against "system": the one
# record whose whole purpose is to say who tried, saying nobody in particular.
code, audit = call("GET", "/api/audit?limit=40")
rows = audit.get("entries", audit if isinstance(audit, list) else [])
refusals = [r for r in rows if r.get("action") == "console.refused"]
ck("refused mutations are journalled", bool(refusals), len(rows))
recent = refusals[:6]
ck("a refusal is attributed to the caller, not to the system",
   any("anonymous" in str(r.get("actor_label", "")) for r in recent),
   [r.get("actor_label") for r in recent])
ck("a refusal records which path was attempted",
   any("/api/" in str(r.get("detail", "")) for r in recent),
   [r.get("detail") for r in recent])
logins = [r for r in rows if r.get("action") == "console.login"]
ck("a successful login names the operator",
   any(r.get("outcome") == "ok" and "admin" in str(r.get("actor_label", ""))
       for r in logins), [r.get("actor_label") for r in logins[:4]])
ck("a failed login is recorded too",
   any(r.get("outcome") == "refused" for r in logins))

print("\n--- the chain still verifies after all of that ---")
code, health = call("GET", "/health")
ck("audit chain intact", health.get("audit", {}).get("intact") is True, health.get("audit"))

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
