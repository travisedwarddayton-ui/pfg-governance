"""Named identity for the administration console.

WHAT THE REQUIREMENT ACTUALLY SAYS

REQ-20: "A person reaching the administration console identifies themselves
before they can change a policy or withhold a document." The operative word is
CHANGE. Annexe 3 of the engagement requires `contrôle d'accès nominatif` and
`gestion des identifiants`, and the actions those clauses exist for are the
mutating ones: activating a rule, withholding a document, erasing one.

So reads stay open and writes do not. That is not a compromise for the sake of
the demo, it is the shape of the requirement. A governance console whose most
consequential actions were the least attributable was the defect; being able to
LOOK at the corpus was never it.

WHY NOT AN IDENTITY PROVIDER

REQ-18 constrains every answer here: five polyvalent people, no data engineer,
no data scientist, and the previous programme died of being sized for a company
ten times larger. An OIDC integration is the correct long term answer and the
wrong thing to require before anyone can withhold a document. Operators are a
list of names and password hashes; the upgrade path to an IdP is to replace this
module, and nothing else changes because the rest of the app only ever sees an
`Actor`.

FAIL CLOSED

With no operator configured, mutations are refused rather than allowed. An empty
operator list is not "authentication is off", it is "nobody is authorised yet".
A startup that generates and prints a first operator, the same way the OAuth
passphrase already does, keeps that from being a lockout.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time

SESSION_COOKIE = "pfg_operator"
SESSION_TTL = int(os.getenv("CONSOLE_SESSION_TTL", str(12 * 3600)))

# Whether the console guards mutations at all. Default on. Turning it off is a
# deliberate act that should appear in a deployment diff, not a default nobody
# noticed.
ENABLED = os.getenv("CONSOLE_AUTH", "1").strip().lower() not in ("0", "off", "false")

_SECRET = os.getenv("CONSOLE_SECRET", "").strip() or secrets.token_hex(32)
SECRET_GENERATED = not os.getenv("CONSOLE_SECRET", "").strip()

# CONSOLE_OPERATORS = "vanessa:<sha256>,elric:<sha256>"
_RAW = os.getenv("CONSOLE_OPERATORS", "").strip()
OPERATORS: dict[str, str] = {}
for part in filter(None, (p.strip() for p in _RAW.split(","))):
    if ":" in part:
        name, digest = part.split(":", 1)
        OPERATORS[name.strip()] = digest.strip().lower()

# No operator configured means nobody can act. Generate one so the console is
# usable, and print it loudly, exactly as the OAuth passphrase does.
BOOTSTRAP_PASSWORD = ""
if ENABLED and not OPERATORS:
    BOOTSTRAP_PASSWORD = secrets.token_urlsafe(12)
    OPERATORS["admin"] = hashlib.sha256(BOOTSTRAP_PASSWORD.encode()).hexdigest()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def check(name: str, password: str) -> bool:
    """Constant time comparison, and a constant time miss for an unknown name.

    Comparing with == leaks the password prefix by timing, and returning early on
    an unknown operator leaks which names exist. Neither matters much on a
    console behind a VPN and both are free to avoid.
    """
    expected = OPERATORS.get(name, "")
    got = hash_password(password)
    if not expected:
        hmac.compare_digest(got, got)      # keep the timing shape
        return False
    return hmac.compare_digest(expected, got)


def issue(name: str) -> str:
    """A signed, expiring session token. No server side session store, because a
    store is state to operate and this carries everything it needs."""
    expires = int(time.time()) + SESSION_TTL
    body = f"{name}:{expires}"
    sig = hmac.new(_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}:{sig}"


def verify(token: str) -> str | None:
    """Return the operator name, or None. Never raises on malformed input."""
    try:
        name, expires, sig = (token or "").rsplit(":", 2)
    except ValueError:
        return None
    body = f"{name}:{expires}"
    want = hmac.new(_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want, sig):
        return None
    try:
        if int(expires) < int(time.time()):
            return None
    except ValueError:
        return None
    return name or None


def operator_for(request) -> str | None:
    """The authenticated operator for a request, if any.

    Accepts the session cookie or a bearer token, so a deployment script can act
    without a browser. Both carry the same signed value, so there is one thing to
    revoke and one thing to reason about.
    """
    tok = request.cookies.get(SESSION_COOKIE)
    if not tok:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            tok = auth[7:].strip()
    return verify(tok) if tok else None
