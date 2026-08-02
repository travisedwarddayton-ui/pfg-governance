"""Can concurrent writers fork the chain? The old design could. Prove this one cannot."""
import multiprocessing as mp, os, sys, threading
sys.path.insert(0, "/srv")
# This suite DESTROYED the production ledger once. The first version used
# os.environ.setdefault, which is a no op because the image already sets
# LEDGER_PATH, so both the path assignment AND the os.remove below resolved to
# the real ledger: it was deleted and rebuilt with 600 stress rows, taking the
# migrated chain and an erasure certificate with it.
#
# A guard that depends on getting one line right is not a guard. The path is now
# a directory this process creates, so there is no production path for it to
# name even if the environment says otherwise.
import tempfile
_SANDBOX = tempfile.mkdtemp(prefix="pfg-fork-test-")
os.environ["LEDGER_PATH"] = os.path.join(_SANDBOX, "fork_test.db")
from app import ledger

def burst(tag, n=60):
    for i in range(n):
        ledger.append("stress.append", None, {"tag": tag, "i": i},
                      actor=ledger.Actor("system", f"w-{tag}", f"writer {tag}"))

if __name__ == "__main__":
    assert ledger.LEDGER_PATH.startswith(_SANDBOX), (
        f"refusing to run: {ledger.LEDGER_PATH} is outside this test's own "
        f"directory {_SANDBOX}")
    # Nothing to delete: the directory was created empty a moment ago.
    ledger.connect()

    # 6 threads in this process
    ts = [threading.Thread(target=burst, args=(f"t{i}",)) for i in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    # 4 SEPARATE PROCESSES. a threading.RLock cannot serialise these at all.
    ps = [mp.Process(target=burst, args=(f"p{i}",)) for i in range(4)]
    [p.start() for p in ps]; [p.join() for p in ps]

    v = ledger.verify_chain()
    con = ledger.connect()
    total = con.execute("SELECT count(*) FROM audit_log").fetchone()[0]
    distinct_seq = con.execute("SELECT count(DISTINCT seq) FROM audit_log").fetchone()[0]
    distinct_hash = con.execute("SELECT count(DISTINCT hash) FROM audit_log").fetchone()[0]
    dupe_prev = con.execute(
        "SELECT count(*) FROM (SELECT prev_hash FROM audit_log GROUP BY prev_hash HAVING count(*)>1)"
    ).fetchone()[0]
    print(f"writers          : 6 threads + 4 processes, 60 appends each = 600 expected")
    print(f"rows written     : {total}")
    print(f"distinct seq     : {distinct_seq}   (a fork would repeat a seq)")
    print(f"distinct hash    : {distinct_hash}")
    print(f"forked prev_hash : {dupe_prev}   (a fork = two rows claiming the same parent)")
    print(f"chain verify     : {v}")
    ok = (total == 600 and distinct_seq == 600 and distinct_hash == 600
          and dupe_prev == 0 and v["intact"])
    print("\n" + ("PASS  no fork under 10 concurrent writers across 5 processes"
                  if ok else "FAIL  the chain forked"))
    sys.exit(0 if ok else 1)
