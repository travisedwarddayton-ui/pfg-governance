"""Validate the skill zip against the documented constraints."""
import re, sys, zipfile

FAILS = []
def check(label, ok, note=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f": {note}" if note else ""))
    if not ok: FAILS.append(label)

z = zipfile.ZipFile("skill.zip")
names = z.namelist()

check("folder at the zip root, not a bare SKILL.md",
      all("/" in n for n in names) and any(n.endswith("/SKILL.md") for n in names),
      ", ".join(names))

body = z.read("pfg-governed-corpus/SKILL.md").decode()
m = re.match(r"^---\n(.*?)\n---\n(.*)$", body, re.S)
check("has YAML frontmatter", bool(m))
fm, md = m.group(1), m.group(2)

name = re.search(r"^name:\s*(\S+)", fm, re.M).group(1)
check("name present", bool(name), repr(name))
check("name <= 64 chars", len(name) <= 64, str(len(name)))
check("name is lowercase letters, numbers, hyphens only",
      bool(re.fullmatch(r"[a-z0-9-]+", name)))
check("name avoids the reserved words",
      "claude" not in name.lower() and "anthropic" not in name.lower())

d = re.search(r"^description:\s*>-\n((?:\s{2,}.*\n)+)", fm, re.M)
desc = " ".join(l.strip() for l in d.group(1).splitlines()) if d else ""
check("description non-empty", len(desc) > 0)
check("description <= 1024 chars", len(desc) <= 1024, str(len(desc)))
check("description says what AND when",
      "Use whenever" in desc or "Use when" in desc)

tag = re.compile(r"<[a-zA-Z/][^>]*>")
check("no XML tags in name or description", not tag.search(name + desc))

check("body states it does not connect",
      "does not connect" in md.lower())
check("instructs catalogue first", "describe_catalogue()" in md)
check("covers refusals", "refusal" in md.lower())
check("tells it not to route around a refusal",
      "route around" in md.lower())

ref = z.read("pfg-governed-corpus/REFERENCE.md").decode()
check("reference generated from the live views",
      "v_documents" in ref and "v_governance" in ref)
check("reference carries live column types", "| Column | Type |" in ref)

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
sys.exit(1 if FAILS else 0)
