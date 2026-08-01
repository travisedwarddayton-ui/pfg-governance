"""Can concurrent writers fork the chain? The old design could. Prove this one cannot."""
import multiprocessing as mp, os, sys, threading
sys.path.insert(0, "/srv")
# MUST be an assignment, not setdefault: the image already sets LEDGER_PATH, so
# setdefault was a no op and this suite appended 600 stress rows straight into
# the PRODUCTION chain. Append only means that cannot be undone, which is the
# point of the chain and was a good reminder to get this right.
os.environ["LEDGER_PATH"] = "/data/ledger/fork_test.db"
from app import ledger

def burst(tag, n=60):
    for i in range(n):
        ledger.append("stress.append", None, {"tag": tag, "i": i},
                      actor=ledger.Actor("system", f"w-{tag}", f"writer {tag}"))

if __name__ == "__main__":
    assert ledger.LEDGER_PATH.endswith("fork_test.db"), (
        f"refusing to run: this would write to {ledger.LEDGER_PATH}")
    try: os.remove(os.environ["LEDGER_PATH"])
    except OSError: pass
    for suffix in ("-wal", "-shm"):
        try: os.remove(os.environ["LEDGER_PATH"] + suffix)
        except OSError: pass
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
