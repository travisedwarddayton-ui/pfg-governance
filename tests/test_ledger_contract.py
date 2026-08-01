"""Verify the ledger against the contractual obligations it was built for."""
import json, sys, urllib.parse, urllib.request as U

BASE = "http://localhost:8123"
FAILS = []


def http(method, path, form=None):
    body = urllib.parse.urlencode(form).encode() if form is not None else None
    h = {"Content-Type": "application/x-www-form-urlencoded"} if form is not None else {}
    req = U.Request(BASE + path, data=body, headers=h, method=method)
    try:
        r = U.urlopen(req, timeout=60)
        return r.status, json.loads(r.read().decode() or "{}")
    except U.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" (want {want!r})"))
    if not ok:
        FAILS.append(label)


def near(label, cond, note=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' ' + note) if note else ''}")
    if not cond:
        FAILS.append(label)


print("\n=== 1. the chain survived the move ===")
_, L = http("GET", "/api/ledger")
c = L["chain"]
check("chain intact", c["intact"], True)
near("imported v1 rows kept their original hashes", c["imported_v1"] == 177,
     f"(v1={c['imported_v1']})")
near("native v2 rows appended after", c["native_v2"] > 0, f"(v2={c['native_v2']})")
near("one continuous chain, two payload formats",
     c["entries"] == c["imported_v1"] + c["native_v2"])
print(f"     head {c['head'][:32]}...")
print(f"     ledger at {L['stats']['path']}")

print("\n=== 2. controle d'acces nominatif: does the record name anyone? ===")
_, before = http("GET", "/api/ledger")
http("GET", "/api/stats")                       # generates console activity
_, docs = http("GET", "/api/documents")
d = next(x for x in docs["documents"] if x["status"] == "ready")
http("POST", f"/api/document/{d['doc_id']}/exclude",
     form={"excluded": "true", "reason": "ledger test"})
_, L2 = http("GET", "/api/ledger")
_, audit = http("GET", "/api/audit?limit=5")
entries = audit.get("entries", audit) if isinstance(audit, dict) else audit
last = entries[0] if isinstance(entries, list) and entries else {}
near("audit row carries actor_kind", bool(last.get("actor_kind")), str(last.get("actor_kind")))
near("audit row carries actor_id", bool(last.get("actor_id")), str(last.get("actor_id")))
near("actor label is honest about the missing login",
     "unauthenticated" in str(last.get("actor_label", "")), str(last.get("actor_label"))[:60])
near("audit row carries a partition (cloisonnement)", bool(last.get("scope")),
     str(last.get("scope")))

print("\n=== 3. exclusion + evidence commit together, and views see it live ===")
_, docs2 = http("GET", "/api/documents")
row = next(x for x in docs2["documents"] if x["doc_id"] == d["doc_id"])
check("document reports excluded", row["excluded"], True)
check("and is not queryable", row["queryable"], False)
near("excluded_by names the actor", "console" in str(row["excluded_by"]),
     str(row["excluded_by"])[:50])
st, res = http("POST", f"/api/document/{d['doc_id']}/exclude", form={"excluded": "false"})
check("put back", res["excluded"], False)

print("\n=== 4. droits des personnes: certified erasure with proof retained ===")
# use the already-denied document so nothing demo-critical is destroyed
_, docs3 = http("GET", "/api/documents")
victim = next((x for x in docs3["documents"] if x["status"] == "denied"), None)
if not victim:
    print("  SKIP no denied document to erase")
else:
    before_chain = http("GET", "/api/ledger")[1]["chain"]["entries"]
    st, er = http("POST", f"/api/document/{victim['doc_id']}/erase",
                  form={"reason": "data subject request, test"})
    check("erase returns 200", st, 200)
    near("certificate issued", len(er.get("certificate", "")) == 64,
         er.get("certificate", "")[:24] + "...")
    near("rows purged recorded", er.get("rows_purged") is not None,
         f"purged={er.get('rows_purged')} objects={er.get('objects_removed')}")
    _, L3 = http("GET", "/api/ledger")
    check("chain still intact after erasure", L3["chain"]["intact"], True)
    near("chain GREW, history not deleted",
         L3["chain"]["entries"] > before_chain,
         f"{before_chain} -> {L3['chain']['entries']}")
    near("erasure register holds the proof", len(L3["erasures"]) >= 1)
    _, docs4 = http("GET", "/api/documents")
    v = next(x for x in docs4["documents"] if x["doc_id"] == victim["doc_id"])
    check("document now erased", v["status"], "erased")
    check("and unreachable", v["queryable"], False)

print("\n=== 5. outbox: every object touch left an intent ===")
_, L4 = http("GET", "/api/ledger")
s = L4["stats"]
near("no intent left pending", s["object_ops_pending"] == 0, f"pending={s['object_ops_pending']}")
print(f"     erasures={s['erasures']} exclusions={s['exclusions']} "
      f"actors={s['actors']} scopes={s['scopes']}")

print("\n=== 6. the whole thing still verifies ===")
_, H = http("GET", "/health")
check("health chain intact", H["audit"]["intact"], True)
near("health reports the full chain", H["audit"]["entries"] == L4["chain"]["entries"])

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
sys.exit(1 if FAILS else 0)
