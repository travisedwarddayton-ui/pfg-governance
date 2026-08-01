"""The Skill's script reaches the corpus, and is still governed when it does."""
import json, subprocess, sys, urllib.request, zipfile, io, os, tempfile

# The bundled script targets the public host, and tokens are bound to the
# resource they were minted for, so minting from localhost gets a correct 401.
# That is audience binding working; mint from the origin the script will use.
BASE = os.getenv("PFG_BASE", "http://localhost:8123")
TOKEN_BASE = os.getenv("PFG_PUBLIC", "https://pfg.realtimedata.ai")
# This suite hit the same 403 the script did: Cloudflare refuses the default
# Python-urllib agent. Left as a named constant so the reason is obvious.
UA = {"User-Agent": "pfg-test-suite/1.0"}
# A genuinely different origin, only to prove a mismatched token is refused.
OTHER = os.getenv("PFG_BASE", "http://localhost:8123")
FAILS = []
def check(label, ok, note=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f": {note}" if note else ""))
    if not ok: FAILS.append(label)

d = tempfile.mkdtemp()
# The script is bound to the origin the zip was generated from, so the zip and
# the token must come from the SAME origin or audience binding correctly refuses.
# The first version of this suite mixed them and failed for that reason.
with urllib.request.urlopen(urllib.request.Request(
        TOKEN_BASE + "/api/connect/skill.zip?v=suite", headers=UA)) as r:
    zipfile.ZipFile(io.BytesIO(r.read())).extractall(d)
S = os.path.join(d, "pfg-governed-corpus", "scripts", "pfg_query.py")
check("script is bundled in the Skill", os.path.exists(S))

run = lambda *a: subprocess.run([sys.executable, S, *a], capture_output=True, text=True)

out = run("probe")
check("probe reaches the host with no credential", "REACHABLE" in out.stdout, out.stderr[:80])
check("probe prints a real newline, not the two characters",
      "\\nREACHABLE" not in out.stdout)

with urllib.request.urlopen(urllib.request.Request(
        TOKEN_BASE + "/api/connect/agent-token", method="POST",
        data=b"label=skill+route+suite&ttl_days=1",
        headers={"Content-Type": "application/x-www-form-urlencoded", **UA})) as r:
    tok = json.load(r)["token"]

out = run("tools", "--token", tok)
tools = json.loads(out.stdout) if out.stdout.strip().startswith("[") else []
check("speaks MCP and lists the tools", len(tools) == 12, str(len(tools)))

out = run("sql", "SELECT count(*) n FROM v_documents", "--token", tok)
check("governed view resolves", "rows" in out.stdout)

out = run("sql", "SELECT * FROM documents", "--token", tok)
check("BASE TABLE STILL REFUSED through this route",
      "not a governed view" in out.stdout)

out = run("sql", "DELETE FROM v_documents", "--token", tok)
check("WRITE STILL REFUSED through this route",
      "only SELECT and WITH" in out.stdout)

# Re-prove the property that made the first version of this suite fail.
import subprocess as sp
bad = json.loads(sp.run([sys.executable, "-c", f"""
import json,urllib.request
r=urllib.request.Request("{OTHER}/api/connect/agent-token",method="POST",
  data=b"label=wrong+audience&ttl_days=1",
  headers={{"Content-Type":"application/x-www-form-urlencoded"}})
print(json.dumps(json.load(urllib.request.urlopen(r))))"""],
    capture_output=True, text=True).stdout)
out = run("tools", "--token", bad["token"])
check("a token minted for another origin is REFUSED",
      out.returncode != 0 or "tools" not in out.stdout)

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
sys.exit(1 if FAILS else 0)
