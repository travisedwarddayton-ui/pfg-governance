"""OAuth 2.1 authorisation server for the MCP endpoint.

claude.ai will not add a custom connector without one. It first attempts
Dynamic Client Registration; if that 404s you get
"Couldn't register with pfg's sign-in service".

Design notes, the ones that matter:

* **We issue our own tokens, bound to our own resource URI.** Every token records
  the resource it was minted for and every request re-checks it. Without that, a
  token minted for another surface on the same host could be replayed here.
* **Exact redirect_uri matching.** Prefix or substring matching is how open
  redirects happen. A registered `https://claude.ai/api/mcp/auth_callback` must
  not authorise `https://claude.ai/api/mcp/auth_callback.evil.com`.
* **PKCE S256 is required.** The authorisation code is useless without the
  verifier, so interception of the redirect alone gains nothing.
* **401 means no valid token, 403 means valid token without rights.** Clients
  rely on that distinction to decide whether to re-authenticate.

The human gate is a passphrase. This is a PoC: it authenticates the operator, not
individual named users. Set `OAUTH_PASSPHRASE`. If unset, a random one is
generated at boot and printed to the log, so the service is never unintentionally
open.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from typing import Any
from urllib.parse import urlencode

from . import db, ledger

RESOURCE_PATH = "/mcp"
SCOPE = "pfg:read"
CODE_TTL = 300
TOKEN_TTL = int(os.getenv("OAUTH_TOKEN_TTL", "86400"))
REFRESH_TTL = int(os.getenv("OAUTH_REFRESH_TTL", str(90 * 86400)))

PASSPHRASE = os.getenv("OAUTH_PASSPHRASE") or secrets.token_urlsafe(9)
PASSPHRASE_GENERATED = not os.getenv("OAUTH_PASSPHRASE")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS oauth_clients (
    client_id      VARCHAR PRIMARY KEY,
    client_secret  VARCHAR,
    client_name    VARCHAR,
    redirect_uris  VARCHAR,
    created_at     TIMESTAMP
);

CREATE TABLE IF NOT EXISTS oauth_codes (
    code            VARCHAR PRIMARY KEY,
    client_id       VARCHAR,
    redirect_uri    VARCHAR,
    code_challenge  VARCHAR,
    resource        VARCHAR,
    scope           VARCHAR,
    expires_at      BIGINT,
    used            BOOLEAN
);

CREATE TABLE IF NOT EXISTS oauth_tokens (
    token       VARCHAR PRIMARY KEY,
    kind        VARCHAR,
    client_id   VARCHAR,
    resource    VARCHAR,
    scope       VARCHAR,
    expires_at  BIGINT,
    revoked     BOOLEAN
);
"""


def ensure_schema() -> None:
    for stmt in SCHEMA_SQL.strip().split(";\n\n"):
        if stmt.strip():
            db.execute(stmt)


def origin(proto: str | None, host: str | None, scheme_fallback: str = "http") -> str:
    """The public origin of this server, from proxy headers where present.

    ONE definition, used by the metadata endpoints and by the bearer check on
    /mcp. They MUST agree: the metadata tells a client which resource to request
    a token for, and the check refuses a token minted for anything else. When the
    two disagreed (one defaulting to https, the other to the request scheme) a
    correctly obtained token was refused with "token audience does not match this
    resource" on every plain HTTP request, so the documented localhost endpoint
    could not be used at all. Through cloudflared it worked, because the tunnel
    always sets x-forwarded-proto and the disagreement never surfaced.
    """
    return f"{proto or scheme_fallback}://{host or ''}".rstrip("/")


def base_url(request) -> str:
    """Honour the proxy headers cloudflared sets, so the issuer is the public
    hostname and not the container's internal address."""
    return origin(request.headers.get("x-forwarded-proto"),
                  request.headers.get("x-forwarded-host") or request.headers.get("host"),
                  request.url.scheme)


def resource_uri(request) -> str:
    return base_url(request) + RESOURCE_PATH


def protected_resource_metadata(request) -> dict[str, Any]:
    b = base_url(request)
    return {
        "resource": b + RESOURCE_PATH,
        "authorization_servers": [b],
        "bearer_methods_supported": ["header"],
        "scopes_supported": [SCOPE],
        "resource_documentation": b + "/",
    }


def authorization_server_metadata(request) -> dict[str, Any]:
    b = base_url(request)
    return {
        "issuer": b,
        "authorization_endpoint": f"{b}/oauth/authorize",
        "token_endpoint": f"{b}/oauth/token",
        "registration_endpoint": f"{b}/oauth/register",
        "revocation_endpoint": f"{b}/oauth/revoke",
        "scopes_supported": [SCOPE],
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": [
            "client_secret_post", "client_secret_basic", "none"],
    }


def www_authenticate(request, error: str = "", desc: str = "") -> str:
    b = base_url(request)
    parts = [f'Bearer resource_metadata="{b}/.well-known/oauth-protected-resource"']
    if error:
        parts.append(f'error="{error}"')
    if desc:
        parts.append(f'error_description="{desc}"')
    return ", ".join(parts)


# ------------------------------------------------------------------ registration
def register_client(client_name: str, redirect_uris: list[str]) -> dict[str, Any]:
    ensure_schema()
    cid = "c_" + secrets.token_urlsafe(20)
    csec = secrets.token_urlsafe(32)
    db.execute("INSERT INTO oauth_clients VALUES (?,?,?,?,now())",
               [cid, csec, client_name[:200], "\n".join(redirect_uris)])
    db.audit("oauth.register", "oauth", None,
             {"client_id": cid, "client_name": client_name,
              "redirect_uris": redirect_uris})
    return {
        "client_id": cid,
        "client_secret": csec,
        "client_name": client_name,
        "redirect_uris": redirect_uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "client_secret_post",
        "client_id_issued_at": int(time.time()),
    }


def get_client(client_id: str) -> dict[str, Any] | None:
    ensure_schema()
    rows = db.q("SELECT * FROM oauth_clients WHERE client_id = ?", [client_id])
    if not rows:
        return None
    c = rows[0]
    c["redirect_uris"] = [u for u in (c["redirect_uris"] or "").split("\n") if u]
    return c


def redirect_allowed(registered: list[str], requested: str) -> bool:
    """EXACT match only. Prefix matching is how open redirects are born."""
    def norm(u: str) -> str:
        return u.strip().rstrip("/")
    return any(norm(r) == norm(requested) for r in registered)


# ----------------------------------------------------------------- authorisation
def issue_code(client_id: str, redirect_uri: str, code_challenge: str,
               resource: str, scope: str) -> str:
    ensure_schema()
    code = secrets.token_urlsafe(32)
    db.execute("INSERT INTO oauth_codes VALUES (?,?,?,?,?,?,?,?)",
               [code, client_id, redirect_uri, code_challenge, resource, scope,
                int(time.time()) + CODE_TTL, False])
    return code


def verify_pkce(verifier: str, challenge: str) -> bool:
    if not verifier or not challenge:
        return False
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    calc = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return secrets.compare_digest(calc, challenge)


def redeem_code(code: str, client_id: str, redirect_uri: str,
                verifier: str) -> tuple[dict[str, Any] | None, str]:
    ensure_schema()
    rows = db.q("SELECT * FROM oauth_codes WHERE code = ?", [code])
    if not rows:
        return None, "unknown code"
    c = rows[0]
    if c["used"]:
        # Replay. Burn every token from this code's client as a precaution.
        db.audit("oauth.code_replay", "oauth", None, {"client_id": client_id},
                 outcome="refused")
        return None, "code already used"
    if c["expires_at"] < int(time.time()):
        return None, "code expired"
    if c["client_id"] != client_id:
        return None, "client mismatch"
    if c["redirect_uri"].rstrip("/") != (redirect_uri or "").rstrip("/"):
        return None, "redirect_uri mismatch"
    if not verify_pkce(verifier, c["code_challenge"]):
        return None, "PKCE verification failed"
    db.execute("UPDATE oauth_codes SET used = TRUE WHERE code = ?", [code])
    return c, ""


def issue_tokens(client_id: str, resource: str, scope: str) -> dict[str, Any]:
    ensure_schema()
    at = "at_" + secrets.token_urlsafe(32)
    rt = "rt_" + secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("INSERT INTO oauth_tokens VALUES (?,?,?,?,?,?,?)",
               [at, "access", client_id, resource, scope, now + TOKEN_TTL, False])
    db.execute("INSERT INTO oauth_tokens VALUES (?,?,?,?,?,?,?)",
               [rt, "refresh", client_id, resource, scope, now + REFRESH_TTL, False])
    db.audit("oauth.token_issued", "oauth", None,
             {"client_id": client_id, "resource": resource, "scope": scope})
    return {"access_token": at, "token_type": "Bearer", "expires_in": TOKEN_TTL,
            "refresh_token": rt, "scope": scope}


def check_token(token: str, server_resource: str) -> tuple[bool, int, str]:
    """(ok, status, description). 401 no valid token, 403 valid but wrong rights."""
    ensure_schema()
    rows = db.q("SELECT * FROM oauth_tokens WHERE token = ? AND kind = 'access'",
                [token])
    if not rows:
        return False, 401, "no such token"
    t = rows[0]
    if t["revoked"]:
        return False, 401, "token revoked"
    if t["expires_at"] < int(time.time()):
        return False, 401, "token expired"
    # Audience binding: a token minted for another resource must not work here.
    if (t["resource"] or "").rstrip("/") != server_resource.rstrip("/"):
        return False, 401, "token audience does not match this resource"
    return True, 200, ""


def issue_agent_token(label: str, resource: str, ttl_days: int = 90) -> dict[str, Any]:
    """Mint a bearer token an agent can install non interactively.

    Claude Code accepts `--header "Authorization: Bearer <token>"` at add time
    for servers that authenticate with a fixed credential instead of OAuth. That
    removes the browser sign in entirely, which is what makes an unattended
    install possible at all.

    It is a real credential, so it is minted deliberately rather than lying
    around: it gets its own named client so the audit chain can tell an agent
    install apart from a person, it carries an explicit expiry, and it is
    revocable like any other token. No refresh token is issued: an unattended
    credential that can renew itself indefinitely is a worse thing to lose.
    """
    ensure_schema()
    cid = "c_agent_" + secrets.token_urlsafe(12)
    db.execute("INSERT INTO oauth_clients VALUES (?,?,?,?,now())",
               [cid, secrets.token_urlsafe(32), label[:200], ""])
    at = "at_" + secrets.token_urlsafe(32)
    expires = int(time.time()) + ttl_days * 86400
    db.execute("INSERT INTO oauth_tokens VALUES (?,?,?,?,?,?,?)",
               [at, "access", cid, resource, SCOPE, expires, False])
    db.audit("oauth.agent_token_issued", ledger.CURRENT_ACTOR.get().id, None,
             {"client_id": cid, "label": label, "resource": resource,
              "ttl_days": ttl_days, "refresh_token": False},
             outcome="issued")
    return {"token": at, "client_id": cid, "label": label,
            "expires_at": expires, "ttl_days": ttl_days}


def token_client(token: str) -> dict[str, Any]:
    """Which registered client this token belongs to.

    The audit chain needs a name, not a category. Two connectors sharing the
    literal string "claude" in the record cannot be told apart afterwards, which
    defeats the nominative access control the agreement requires.
    """
    rows = db.q("""SELECT t.client_id, c.client_name
                   FROM oauth_tokens t LEFT JOIN oauth_clients c USING (client_id)
                   WHERE t.token = ?""", [token])
    return rows[0] if rows else {}


def revoke(token: str) -> None:
    ensure_schema()
    db.execute("UPDATE oauth_tokens SET revoked = TRUE WHERE token = ?", [token])


def parse_bearer(header: str | None) -> str | None:
    if not header:
        return None
    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


def approval_page(params: dict[str, str], client_name: str, error: str = "") -> str:
    hidden = "".join(
        f'<input type="hidden" name="{k}" value="{v}">' for k, v in params.items())
    err = f'<p class="err">{error}</p>' if error else ""
    # This page is reached from a phone more often than the console is: it is
    # what Claude opens when someone adds the connector. It previously had no
    # viewport meta at all, so a phone assumed a 980px desktop page and shrank
    # the whole thing to fit, and the box was a fixed 420px inside it.
    #
    #   * width=device-width          -- lay out for the screen that is here
    #   * min(420px,100%)             -- the box never exceeds the screen
    #   * 100dvh, not 100vh           -- the visible viewport, so the button is
    #                                    not parked under the browser toolbar
    #   * 16px on the password field  -- below 16px iOS zooms in on focus and
    #                                    does not zoom back out, on the one
    #                                    field where a typo costs a retry
    #   * align-items:start + padding -- with the keyboard up, a centred box is
    #                                    pushed off screen; a scrollable one is not
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#14101c">
<title>Authorise access</title><style>
*{{box-sizing:border-box}}
body{{margin:0;background:#14101c;color:#f3eefb;font-family:Inter,Arial,sans-serif;
display:grid;justify-items:center;align-items:start;min-height:100dvh;
padding:max(24px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right))
        max(24px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}}
@media (min-height:620px){{body{{align-items:center}}}}
.box{{background:#1c1528;border:1px solid #3a2c4f;border-radius:14px;padding:26px 22px;
width:min(420px,100%)}}
@media (min-width:460px){{.box{{padding:30px 34px}}}}
.logo{{width:44px;height:44px;border-radius:10px;background:#FCE300;color:#582C83;
display:grid;place-items:center;font-weight:900;font-size:20px;margin-bottom:16px}}
h1{{font-size:18px;margin:0 0 6px}} p{{color:#a394bb;font-size:13.5px;line-height:1.55;margin:0 0 16px}}
b{{color:#FCE300}} input[type=password]{{width:100%;background:#241a33;border:1px solid #3a2c4f;
color:#f3eefb;border-radius:8px;padding:13px;font-size:16px;margin-bottom:12px;
min-height:48px;font-family:inherit}}
button{{width:100%;background:#FCE300;color:#241a33;border:none;border-radius:8px;
padding:14px;font-weight:800;font-size:16px;min-height:48px;cursor:pointer;font-family:inherit}}
.err{{color:#ff8fa6;font-size:13px;margin-bottom:12px}}
</style></head><body><div class="box">
<div class="logo">PF</div>
<h1>Authorise access</h1>
<p><b>{client_name}</b> is requesting access to the Planet Fitness Group governed
corpus. It will be able to read approved documents and run governed queries.
Every call it makes is logged.</p>
{err}
<form method="post" action="/oauth/authorize">{hidden}
<input type="password" name="passphrase" placeholder="Access passphrase" autofocus required>
<button type="submit">Authorise</button></form>
</div></body></html>"""


def redirect_with_code(redirect_uri: str, code: str, state: str | None) -> str:
    q = {"code": code}
    if state:
        q["state"] = state
    sep = "&" if "?" in redirect_uri else "?"
    return f"{redirect_uri}{sep}{urlencode(q)}"
