# Known issues

## The app process takes SIGBUS under concurrent DuckDB read and write

**Status: open, cause not established. Not fixed.**

### What is observed

The `app` process has died with `SIGBUS (core dumped)` five times, and
supervisord restarted it within about five seconds each time.

    2026-08-02 11:19:09
    2026-08-03 09:29:51
    2026-08-03 09:30:19
    2026-08-03 10:49:25
    2026-08-03 10:49:42

Every occurrence has the same two conditions present at once:

1. A long DuckDB write was in flight, in all five cases a corpus re-derivation
   rewriting `doc_entities` document by document.
2. Another process was reading `/data/duckdb/pfg.duckdb` and its `.wal` whole,
   via `docker exec` and `open(path,"rb").read()`, to take an analysis snapshot.

The service has been stable for over two hours since the second condition
stopped.

### What was ruled out

- **Disk space.** 428 GB free on the volume's filesystem at the time of the
  crashes. SIGBUS on an mmap is the classic out-of-space signature, which is why
  this was checked first.
- **Memory.** The container is unlimited and was using 296 MB of 60 GB. earlyoom
  sends SIGKILL, not SIGBUS, and the journal shows no OOM activity.
- **`docker cp` into the running container.** This was the first theory and it
  was wrong. The 10:49 pair happened after a clean image rebuild with no `docker
  cp` involved. Recorded because the wrong explanation was briefly believed, and
  a plausible story that survives one round of evidence is worth naming so it
  does not get believed twice.

### What is suspected, and not demonstrated

DuckDB memory maps the database file. If the file or its write ahead log is
truncated while a page is mapped, touching that page raises SIGBUS. A checkpoint
truncating the WAL under a concurrent whole file read is a shape that fits, but
the mechanism has not been reproduced deliberately and no kernel log records the
fault, so this remains a hypothesis rather than a finding.

### What to do meanwhile

**Do not read `/data/duckdb/*` directly while the service is running.** Use the
HTTP API, or the MCP tools, which go through the app's own connection. Every
snapshot in this repo's analysis tooling should take that route.
`tests/verify_analysis.py` still copies the files and should be changed.

The blast radius is small and worth stating precisely: the audit chain has
verified intact after every crash, no document or ledger row has been lost, and
the restart is automatic. It is an availability fault, not an integrity one. That
is not a reason to leave it.

### If you want to close it

Reproduce deliberately: run a re-derivation and read the WAL in a tight loop from
a second process. If it reproduces, the fix is either to stop the external reads
or to pin the DuckDB version and check its changelog for mmap and checkpoint
fixes. If it does not reproduce, the correlation is coincidence and the
investigation starts again, which is the outcome this note exists to make
possible rather than to prevent.
