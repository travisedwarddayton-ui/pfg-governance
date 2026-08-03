# Known issues

## The app process takes SIGBUS under concurrent DuckDB read and write

**Status: open, cause not established. Not fixed.**

### What is observed

The `app` process has died with `SIGBUS (core dumped)` six times, and
supervisord restarted it within about five seconds each time.

    2026-08-02 11:19:09
    2026-08-03 09:29:51
    2026-08-03 09:30:19
    2026-08-03 10:49:25
    2026-08-03 10:49:42
    2026-08-03 12:16:45

**One condition is common to all six, and it is not the one first suspected.**
Every crash happened while a corpus re-derivation was in flight: a long run of
DuckDB writes rewriting `doc_entities` document by document, interleaved with
minutes-long model calls.

The earlier version of this note claimed a second necessary condition, an
external process reading the database files whole. The 12:16 crash had no such
read: the only concurrent activity was ordinary HTTP requests. That theory is
dead, and with it the mitigation it implied. Both are left in the history below
rather than quietly edited out.

### What was ruled out

- **Disk space.** 428 GB free on the volume's filesystem at the time of the
  crashes. SIGBUS on an mmap is the classic out-of-space signature, which is why
  this was checked first.
- **Memory.** The container is unlimited and was using 296 MB of 60 GB. earlyoom
  sends SIGKILL, not SIGBUS, and the journal shows no OOM activity.
- **`docker cp` into the running container.** First theory, wrong. The 10:49
  pair happened after a clean image rebuild with no `docker cp` involved.
- **External whole-file reads of the database.** Second theory, also wrong. The
  12:16 crash happened with no such read in progress. It survived one round of
  evidence, which is precisely why it is written down: a plausible story that
  clears its first test will otherwise be believed a second time.

Two wrong theories in a row, both built on a real correlation that then broke,
is itself the finding. The remaining correlation is sustained write load alone,
which is weaker evidence than either of the discarded ones and should be treated
as such.

### What is suspected, and not demonstrated

DuckDB memory maps the database file. If the file or its write ahead log is
truncated while a page is mapped, touching that page raises SIGBUS. A checkpoint
truncating the WAL under a concurrent whole file read is a shape that fits, but
the mechanism has not been reproduced deliberately and no kernel log records the
fault, so this remains a hypothesis rather than a finding.

### What to do meanwhile

There is no mitigation, because there is no established cause. What there is:

**Assume any long write job will be interrupted.** That is now a design
constraint rather than a hypothetical, and it is the part that was actionable.
Re-derivation persists its progress and can resume, so a crash costs the current
document rather than the hour before it. See `/api/corpus/rederive?resume=true`.

**Prefer the HTTP API to reading `/data/duckdb` anyway.** Not as a fix, since
the 12:16 crash disproved that, but because `/api/corpus/vocabulary` exists now
and going through the app's own connection is simply the right way in.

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
