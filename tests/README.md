# Verification suites

These are the tests that were actually run against the live container before each
claim in the top level README was written. They are here so the claims can be
re checked rather than believed.

Two run against the HTTP surface, two run inside the container because they need
the ledger file and the DuckDB extension directly.

| Suite | Runs where | Proves |
|---|---|---|
| `test_exclusion_contract.py` | host, over OAuth + MCP | 30 checks: an excluded document disappears from every governed view **and** every MCP tool that reads a base table, the compliance view keeps it, and including a policy denied document does not resurrect it |
| `test_ledger_contract.py` | host, over HTTP | the migrated chain still verifies, entries name an actor and a partition, exclusion and evidence commit together, erasure issues a certificate while the chain **grows** rather than shrinking |
| `test_chain_concurrency.py` | inside the container | the chain cannot fork under 6 threads plus 4 separate processes. This is the defect the ledger was built for |
| `test_duckdb_sqlite_attach.py` | inside the container | a DuckDB view over the attached ledger reflects external writes immediately, in both directions. The whole split depends on this |

## Running them

```bash
# host side, against the running container
python3 tests/test_exclusion_contract.py
python3 tests/test_ledger_contract.py

# container side
docker cp tests/test_chain_concurrency.py pfg-governance:/tmp/ && \
  docker exec pfg-governance python /tmp/test_chain_concurrency.py
docker cp tests/test_duckdb_sqlite_attach.py pfg-governance:/tmp/ && \
  docker exec pfg-governance python /tmp/test_duckdb_sqlite_attach.py
```

Both host suites exit non zero on failure and print one line per check.

## Two things worth knowing before you run them

**They mutate the live corpus.** The exclusion suite excludes and re includes a
real document, and the ledger suite erases the first `denied` document it finds.
Both restore what they can, but erasure is by design irreversible: run them
against `http://localhost:8123` rather than the public host if the corpus is
staged for a demo.

**`test_chain_concurrency.py` writes to its own ledger file**
(`/data/ledger/fork_test.db`) so it cannot disturb the real chain. It now asserts
that before it runs, and refuses to start otherwise.

It did not always. The first version used `os.environ.setdefault`, and the image
already sets `LEDGER_PATH`, so the guard was a no op and the suite appended 600
`stress.append` rows into the production chain. They are still there, correctly
attributed to `w-t0` through `w-p3`, because **an append only chain means you do
not delete**. Removing them would have been the one action the chain exists to
make detectable. The lesson is in the code comment; the rows are the receipt.

## How the OAuth client in these tests is built

`test_exclusion_contract.py` performs a real Dynamic Client Registration, a real
PKCE S256 authorisation and a real token exchange, then speaks streamable HTTP
MCP. It **discovers** the resource URI from
`/.well-known/oauth-protected-resource` rather than assuming it. That is not
politeness: guessing it produced a correct 401 and exposed a genuine bug, since
the discovery metadata and the bearer check were computing the origin
differently. See bug 3 in the top level README.
