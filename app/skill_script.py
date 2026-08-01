"""The script bundled inside the Skill, kept here as a normal file so it is
readable and testable rather than buried in a string.

It speaks MCP over HTTP directly: initialize, notifications/initialized, then
tools/call. That means the Skill route reuses the same server, the same policy
enforcement and the same audit chain as the connector. It is a different door
into the identical governed room, not a bypass.

**Standard library only.** The sandbox's default network egress is package
managers only, so anything that needed `pip install requests` would fail for a
reason that had nothing to do with whether our host is reachable. urllib removes
that variable.
"""

SCRIPT = r'''#!/usr/bin/env python3
"""Query the Planet Fitness governed corpus over MCP, using only the standard
library so nothing has to be installed first.

    python pfg_query.py probe
    python pfg_query.py tools           --token at_...
    python pfg_query.py catalogue       --token at_...
    python pfg_query.py sql "SELECT count(*) n FROM v_documents" --token at_...
"""
import argparse, json, sys, urllib.error, urllib.request

BASE = "https://pfg.realtimedata.ai"

# Cloudflare 403s the literal default agent "Python-urllib/3.x". Every other
# value passes, including none at all. Without this the request fails at the
# edge and looks exactly like a blocked sandbox, which is a different problem
# with a different owner.
UA = "pfg-governed-corpus-skill/1.0"


def _post(path, payload, token, session=None):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Accept": "application/json, text/event-stream",
                 "Authorization": f"Bearer {token}",
                 "User-Agent": UA,
                 **({"Mcp-Session-Id": session} if session else {})},
        method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        sid = r.headers.get("Mcp-Session-Id")
        body = r.read().decode()
    # Streamable HTTP answers as server sent events; take the data frame.
    for line in body.splitlines():
        if line.startswith("data: "):
            return json.loads(line[6:]), sid
    return (json.loads(body) if body.strip() else None), sid


class Mcp:
    def __init__(self, token):
        self.token, self.sid, self.n = token, None, 0
        r, sid = _post("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2025-06-18",
                                           "capabilities": {},
                                           "clientInfo": {"name": "pfg-skill",
                                                          "version": "1"}}}, token)
        self.sid = sid
        if not r or "result" not in r:
            raise SystemExit(f"initialize failed: {r}")
        _post("/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"},
              token, self.sid)

    def call(self, tool, **args):
        self.n += 1
        r, _ = _post("/mcp", {"jsonrpc": "2.0", "id": 100 + self.n,
                              "method": "tools/call",
                              "params": {"name": tool, "arguments": args}},
                     self.token, self.sid)
        res = (r or {}).get("result", {})
        if "structuredContent" in res:
            return res["structuredContent"]
        for b in res.get("content", []):
            if b.get("type") == "text":
                try:
                    return json.loads(b["text"])
                except ValueError:
                    return b["text"]
        return r

    def tools(self):
        r, _ = _post("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                     self.token, self.sid)
        return [t["name"] for t in (r or {}).get("result", {}).get("tools", [])]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["probe", "tools", "catalogue", "sql"])
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--token", default="")
    p.add_argument("--purpose", default="called from a Skill")
    a = p.parse_args()

    if a.action == "probe":
        # No credential. Answers one question: can this sandbox reach the host.
        req = urllib.request.Request(
            BASE + "/api/skill-probe?note=skill-sandbox",
            headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                print(json.dumps(json.loads(r.read().decode()), indent=2))
                print("\nREACHABLE. Outbound network from this sandbox works.")
        except urllib.error.HTTPError as e:
            # Reached the host and was refused. Not a network problem.
            raise SystemExit(
                f"REACHED THE HOST BUT WAS REFUSED: HTTP {e.code}.\n"
                "The network is fine. Something at the edge or the application "
                "rejected the request, so this is ours to fix, not the "
                "administrator's.")
        except urllib.error.URLError as e:
            # Never got there at all.
            raise SystemExit(
                f"NETWORK BLOCKED: {e.reason}\n"
                "The sandbox could not open a connection. On Team and Enterprise "
                "this is Organization settings, Capabilities, network egress; the "
                "default is package managers only, which does not include this "
                "host. An administrator has to allow it.")
        return

    if not a.token:
        raise SystemExit("--token is required. Ask the user for it; do not guess.")
    m = Mcp(a.token)
    if a.action == "tools":
        print(json.dumps(m.tools(), indent=2))
    elif a.action == "catalogue":
        print(json.dumps(m.call("describe_catalogue", purpose=a.purpose), indent=2))
    else:
        print(json.dumps(m.call("query_corpus", sql=a.query, purpose=a.purpose),
                         indent=2))


if __name__ == "__main__":
    main()
'''
