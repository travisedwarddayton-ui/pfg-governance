import duckdb, sqlite3, os, tempfile
d = tempfile.mkdtemp(); lp = os.path.join(d, "l.db")
s = sqlite3.connect(lp); s.execute("PRAGMA journal_mode=WAL")
s.execute("CREATE TABLE doc_exclusion(doc_id TEXT PRIMARY KEY, excluded INT, reason TEXT)")
s.execute("INSERT INTO doc_exclusion VALUES ('a',1,'first')"); s.commit()

con = duckdb.connect(":memory:")
con.execute("INSTALL sqlite; LOAD sqlite;")
con.execute(f"ATTACH '{lp}' AS ledger (TYPE sqlite, READ_ONLY)")
con.execute("CREATE TABLE documents(doc_id VARCHAR, filename VARCHAR, status VARCHAR)")
con.execute("INSERT INTO documents VALUES ('a','A.pdf','ready'),('b','B.pdf','ready')")
# the real pattern: a duckdb view joining a duckdb table to the live sqlite ledger
con.execute("""CREATE VIEW v_documents AS
  SELECT d.doc_id, d.filename FROM documents d
  LEFT JOIN ledger.doc_exclusion x ON x.doc_id = d.doc_id
  WHERE d.status='ready' AND NOT coalesce(x.excluded, 0)::BOOLEAN""")
print("view sees:", [r[0] for r in con.execute("SELECT doc_id FROM v_documents ORDER BY 1").fetchall()])

# now another process writes to the ledger. does the view pick it up with no re-attach?
w = sqlite3.connect(lp, timeout=5); w.execute("PRAGMA journal_mode=WAL")
w.execute("BEGIN IMMEDIATE"); w.execute("INSERT INTO doc_exclusion VALUES ('b',1,'excluded now')"); w.commit()
print("after external write, view sees:", [r[0] for r in con.execute("SELECT doc_id FROM v_documents ORDER BY 1").fetchall()])
w.execute("BEGIN IMMEDIATE"); w.execute("DELETE FROM doc_exclusion WHERE doc_id='b'"); w.commit()
print("after external delete, view sees:", [r[0] for r in con.execute("SELECT doc_id FROM v_documents ORDER BY 1").fetchall()])
