"""Live smoke test of Canon's integrations against the real services. Run from backend/: python scripts/live_smoke.py (makes real requests; never run in CI)"""
import os, sys, tempfile, traceback
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/smoke.db")
sys.path.insert(0, ".")
from canon import db as dbmod
dbmod.init_db()
from canon.integrations import registry, service
from canon.integrations.base import ExtWork

DOI = "10.1086/261405"          # Becker, "A Theory of the Allocation of Time" (1965)
ARXIV_DOI = "10.48550/arxiv.1706.03762"  # Attention is all you need
results = []

def check(name, fn):
    try:
        out = fn()
        results.append((name, "OK", out))
    except Exception as e:
        results.append((name, "FAIL", f"{e.__class__.__name__}: {e}"[:300]))

R = registry()
def first(ws): return f"{len(ws)} results; first: {ws[0].title[:60]!r} {ws[0].year} {ws[0].authors[:2]} doi={ws[0].doi}" if ws else "0 results"

for n in ["openalex", "semantic_scholar", "crossref", "datacite", "arxiv", "europe_pmc", "open_library", "internet_archive", "doaj"]:
    if n in R: check(f"{n}.search", lambda n=n: first(R[n].search("great transformation polanyi" if n in ("open_library","internet_archive") else "citation analysis", 3)))
for n in ["openalex", "semantic_scholar", "crossref"]:
    check(f"{n}.by_doi", lambda n=n: (lambda w: f"{w.title[:60]!r} {w.year} {w.authors[:1]}" if w else "None")(R[n].by_doi(DOI)))
check("openalex.citations", lambda: first(R["openalex"].citations(R["openalex"].by_doi(DOI).id, 3)))
check("openalex.references", lambda: first(R["openalex"].references(R["openalex"].by_doi(DOI).id, 3)))
check("semantic_scholar.citations", lambda: (lambda ws: f"{len(ws)} edges; contexts on first: {len(ws[0].extra.get('contexts', [])) if ws else 0}; influential: {sum(1 for w in ws if w.extra.get('is_influential'))}")(R["semantic_scholar"].citations(f"DOI:{DOI}", 20)))
check("opencitations.citations", lambda: first(R["opencitations"].citations(DOI, 5)))
check("opencitations.references", lambda: first(R["opencitations"].references(ARXIV_DOI, 5)))
check("crossref.references", lambda: first(R["crossref"].references(ARXIV_DOI, 5)))
check("orcid.authors", lambda: (lambda a: f"{len(a)} people; first: {a[0].name} {a[0].orcid}" if a else "0")(R["orcid"].search_authors("Josiah Carberry", 3)))
check("openalex.authors", lambda: (lambda a: f"{len(a)}; first: {a[0].name} works={a[0].works_count}" if a else "0")(R["openalex"].search_authors("Karl Polanyi", 3)))
check("open_library.authors", lambda: (lambda a: f"{len(a)}; first: {a[0].name}" if a else "0")(R["open_library"].search_authors("Karl Polanyi", 3)))
check("datacite.by_doi", lambda: (lambda w: f"{w.title[:60]!r} {w.year}" if w else "None")(R["datacite"].by_doi("10.5281/zenodo.1234")))
check("europe_pmc.by_doi", lambda: (lambda w: f"{w.title[:60]!r} {w.year}" if w else "None")(R["europe_pmc"].by_doi("10.1038/nature12373")))
check("lookup_doi (merged)", lambda: (lambda d: f"verified={d['verified']} found_in={d['found_in']} oa={len(d.get('oa', []))} errors={d['errors']}")(service.lookup_doi(ARXIV_DOI)))
check("find_oa arXiv paper", lambda: (lambda r: f"{[(l.source, l.kind) for l in r['links']][:6]} errors={r['errors']}")(service.find_oa(ExtWork(title="Attention Is All You Need", source="q", doi=ARXIV_DOI, year=2017))))
check("find_oa book", lambda: (lambda r: f"{[(l.source, l.kind, l.url[:70]) for l in r['links']][:4]} errors={r['errors']}")(service.find_oa(ExtWork(title="The Theory of the Leisure Class", source="q", authors=["Veblen, Thorstein"], year=1899))))
check("federated search", lambda: (lambda d: f"{len(d['results'])} merged; errors={d['errors']}")(service.search("The Great Transformation Polanyi", None, 5)))

for name, st, out in results:
    print(f"[{st}] {name}: {out}")
print(f"\n{sum(1 for r in results if r[1]=='OK')}/{len(results)} OK; contact email set: {bool(os.environ.get('CANON_CONTACT_EMAIL'))}")
