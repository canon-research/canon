"""Open-access and catalogue connectors: Unpaywall, CORE, arXiv, Europe PMC, Open Library, Internet Archive, DOAJ."""
import io

import httpx
import pytest

from canon.integrations import registry
from canon.integrations.base import ExtWork
from canon.integrations.sources import arxiv, core, doaj, europe_pmc, internet_archive, open_library, unpaywall

ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2101.00001v2</id>
    <published>2021-01-04T18:00:00Z</published>
    <title>Markets, Embeddedness
      and Money</title>
    <summary>  We revisit Polanyi.  </summary>
    <author><name>Jane Q. Doe</name></author><author><name>Max van der Berg</name></author>
    <arxiv:doi>10.1000/EMB.2021</arxiv:doi>
    <arxiv:journal_ref>J. Econ. Soc. 4 (2021)</arxiv:journal_ref>
    <arxiv:primary_category term="econ.GN"/>
  </entry>
</feed>"""
EMPTY_ATOM = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'

UNPAYWALL = {
    "doi": "10.1000/gt.1944", "title": "The Great Transformation", "year": 1944, "is_oa": True,
    "z_authors": [{"given": "Karl", "family": "Polanyi"}],
    "oa_locations": [
        {"url": "https://repo.example.org/landing", "url_for_pdf": None, "url_for_landing_page": "https://repo.example.org/landing",
         "version": "acceptedVersion", "license": None, "host_type": "repository", "repository_institution": "Example Repo"},
        {"url": "https://pub.example.org/gt.pdf", "url_for_pdf": "https://pub.example.org/gt.pdf",
         "version": "publishedVersion", "license": "cc-by", "host_type": "publisher"}]}

EPMC = {"resultList": {"result": [{
    "id": "123456", "source": "MED", "pmid": "123456", "pmcid": "PMC999", "doi": "10.1000/epmc.1",
    "title": "Social determinants of health.", "authorString": "Polanyi K, Doe J.", "pubYear": "2010",
    "journalTitle": "Soc Sci Med", "citedByCount": 12, "isOpenAccess": "Y", "license": "cc by",
    "fullTextUrlList": {"fullTextUrl": [
        {"availability": "Open access", "availabilityCode": "OA", "documentStyle": "html", "site": "Europe_PMC",
         "url": "https://europepmc.org/articles/PMC999"},
        {"availability": "Open access", "availabilityCode": "OA", "documentStyle": "pdf", "site": "Europe_PMC",
         "url": "https://europepmc.org/articles/PMC999?pdf=render"},
        {"availability": "Subscription required", "availabilityCode": "S", "documentStyle": "doi", "site": "DOI",
         "url": "https://doi.org/10.1000/epmc.1"}]}}]}}

OL = {"numFound": 1, "docs": [{
    "key": "/works/OL45883W", "title": "The Great Transformation", "author_name": ["Karl Polanyi"],
    "first_publish_year": 1944, "isbn": ["9780807056431"], "ia": ["greattransforma00pola"],
    "ebook_access": "public", "edition_key": ["OL1M"]}]}

IA_SEARCH = {"response": {"numFound": 1, "docs": [{
    "identifier": "greattransforma00pola", "title": "The great transformation", "creator": "Polanyi, Karl", "year": "1944"}]}}
IA_META = {"metadata": {"identifier": "greattransforma00pola", "collection": ["americana"]},
           "files": [{"name": "greattransforma00pola_djvu.txt", "format": "DjVuTXT"},
                     {"name": "greattransforma00pola.pdf", "format": "Text PDF"}]}

DOAJ = {"total": 1, "results": [{"id": "abc123", "bibjson": {
    "title": "Karl Polanyi and the commons", "year": "2019", "abstract": "About commons.",
    "author": [{"name": "Jane Doe"}], "journal": {"title": "Open Econ Review"},
    "identifier": [{"type": "doi", "id": "10.1000/doaj.1"}, {"type": "eissn", "id": "1234-5678"}],
    "link": [{"type": "fulltext", "url": "https://journal.example.org/a/1", "content_type": "HTML"},
             {"type": "fulltext", "url": "https://journal.example.org/a/1.pdf", "content_type": "PDF"}]}}]}


def quiet(web, **except_hosts):
    """Mock every OA host with an empty answer, then let the test override some."""
    web.add("api.openalex.org", lambda r: (404, {}))
    web.add("api.unpaywall.org", lambda r: (404, {}))
    web.add("export.arxiv.org", lambda r: (200, EMPTY_ATOM))
    web.add("www.ebi.ac.uk", lambda r: {"resultList": {"result": []}})
    web.add("openlibrary.org", lambda r: {"docs": []})
    web.add("archive.org", lambda r: {"response": {"docs": []}})
    web.add("doaj.org", lambda r: {"results": []})
    for h, fn in except_hosts.items():
        web.add(h.replace("_", "."), fn)


def tiny_pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 750, text)
    c.showPage()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------- registry

def test_registry_has_oa_sources():
    reg = registry()
    for n in ("unpaywall", "core", "arxiv", "europe_pmc", "open_library", "internet_archive", "doaj"):
        assert n in reg


# ---------------------------------------------------------------- Unpaywall

def test_unpaywall_needs_contact_email(monkeypatch):
    s = unpaywall.SOURCE
    assert not s.usable() and s.status() == "needs_key"
    monkeypatch.setenv("CANON_CONTACT_EMAIL", "scholar@example.org")
    assert s.usable() and s.status() == "ready"


def test_unpaywall_parses_and_sends_email(web, monkeypatch):
    monkeypatch.setenv("CANON_CONTACT_EMAIL", "scholar@example.org")
    seen = []
    web.add("api.unpaywall.org", lambda r: (seen.append(r), UNPAYWALL)[1])
    links = unpaywall.SOURCE.oa_links(ExtWork(title="x", source="q", doi="10.1000/GT.1944"))
    assert seen[0].url.params["email"] == "scholar@example.org"
    assert [(l.kind, l.version, l.license, l.host) for l in links] == [
        ("landing", "acceptedVersion", None, "Example Repo"), ("pdf", "publishedVersion", "cc-by", "publisher")]
    w = unpaywall.SOURCE.by_doi("10.1000/gt.1944")
    assert w.authors == ["Polanyi, Karl"] and w.year == 1944


# ---------------------------------------------------------------- CORE

def test_core_needs_key_then_sends_bearer(web, monkeypatch):
    assert core.SOURCE.status() == "needs_key"
    monkeypatch.setenv("CORE_API_KEY", "k-secret-1234")
    assert core.SOURCE.status() == "ready"
    seen = []
    payload = {"results": [{"id": 77, "title": "Markets and Moral Economy", "doi": "https://doi.org/10.1000/core.1",
                            "authors": [{"name": "Jane Doe"}], "yearPublished": 2015,
                            "downloadUrl": "https://core.ac.uk/download/77.pdf", "documentType": "research"}]}
    web.add("api.core.ac.uk", lambda r: (seen.append(r), payload)[1])
    works = core.SOURCE.search("moral economy", 5)
    assert seen[0].headers["authorization"] == "Bearer k-secret-1234"
    assert seen[0].url.path == "/v3/search/works" and seen[0].url.params["q"] == "moral economy"
    assert works[0].doi == "10.1000/core.1" and works[0].oa_url.endswith("77.pdf") and works[0].authors == ["Doe, Jane"]
    links = core.SOURCE.oa_links(ExtWork(title="", source="q", doi="10.1000/core.1"))
    assert links[0].url.endswith("77.pdf") and links[0].kind == "pdf"


# ---------------------------------------------------------------- arXiv

def test_arxiv_parses_atom(web):
    works = arxiv.parse_feed(ATOM)
    w = works[0]
    assert w.id == "2101.00001" and w.title == "Markets, Embeddedness and Money"
    assert w.doi == "10.1000/emb.2021" and w.year == 2021 and w.kind == "preprint"
    assert w.authors == ["Doe, Jane Q.", "van der Berg, Max"] and w.abstract == "We revisit Polanyi."
    assert w.oa_url == "https://arxiv.org/pdf/2101.00001" and w.extra["category"] == "econ.GN"
    web.add("export.arxiv.org", lambda r: (200, ATOM))
    assert arxiv.SOURCE.search("embeddedness", 3)[0].ids["arxiv"] == "2101.00001"
    assert arxiv.SOURCE.min_interval >= 3


def test_arxiv_oa_by_id_doi_and_title(web):
    calls = []
    web.add("export.arxiv.org", lambda r: (calls.append(dict(r.url.params)), (200, ATOM))[1])
    by_id = arxiv.SOURCE.oa_links(ExtWork(title="", source="q", ids={"arxiv": "2101.00001"}))
    assert by_id[0].url == "https://arxiv.org/pdf/2101.00001" and calls[-1]["id_list"] == "2101.00001"
    assert arxiv.SOURCE.oa_links(ExtWork(title="", source="q", doi="10.1000/emb.2021"))
    assert arxiv.SOURCE.oa_links(ExtWork(title="Markets, embeddedness and money", source="q"))
    assert arxiv.SOURCE.oa_links(ExtWork(title="A wholly different book", source="q")) == []


# ---------------------------------------------------------------- Europe PMC

def test_europe_pmc_parses_search_and_oa(web):
    web.add("www.ebi.ac.uk", lambda r: EPMC)
    w = europe_pmc.SOURCE.search("social determinants", 5)[0]
    assert w.title == "Social determinants of health" and w.authors == ["Polanyi, K", "Doe, J"]
    assert w.year == 2010 and w.ids["pmid"] == "123456" and w.doi == "10.1000/epmc.1"
    assert europe_pmc.SOURCE.by_doi("10.1000/epmc.1").venue == "Soc Sci Med"
    links = europe_pmc.SOURCE.oa_links(ExtWork(title="", source="q", doi="10.1000/epmc.1"))
    assert [l.kind for l in links] == ["pdf", "landing"]  # pdf first; the paywalled DOI link is dropped


def test_europe_pmc_citations_and_references(web):
    paths = []

    def h(r):
        paths.append(r.url.path)
        if r.url.path.endswith("/citations"):
            return {"citationList": {"citation": [{"id": "9", "source": "MED", "title": "Citing paper.",
                                                   "authorString": "Roe R.", "pubYear": 2020, "citedByCount": 1}]}}
        return {"referenceList": {"reference": [{"id": "8", "source": "MED", "title": "Cited paper",
                                                 "authorString": "Poe E.", "pubYear": 1999, "doi": "10.1000/x"}]}}

    web.add("www.ebi.ac.uk", h)
    c = europe_pmc.SOURCE.citations("123456")
    r = europe_pmc.SOURCE.references("123456")
    assert paths == ["/europepmc/webservices/rest/MED/123456/citations", "/europepmc/webservices/rest/MED/123456/references"]
    assert c[0].title == "Citing paper" and c[0].year == 2020 and r[0].doi == "10.1000/x"


# ---------------------------------------------------------------- Open Library

def test_open_library_search_oa_authors(web):
    def h(r):
        if r.url.path == "/search/authors.json":
            return {"docs": [{"key": "OL1A", "name": "Karl Polanyi", "birth_date": "25 October 1886",
                              "death_date": "23 April 1964", "work_count": 40}]}
        return OL

    web.add("openlibrary.org", h)
    w = open_library.SOURCE.search("great transformation", 5)[0]
    assert w.kind == "book" and w.year == 1944 and w.authors == ["Polanyi, Karl"]
    assert w.ids.items() >= {"olid": "OL45883W", "isbn": "9780807056431", "ia": "greattransforma00pola"}.items()
    links = open_library.SOURCE.oa_links(ExtWork(title="The Great Transformation", source="q", authors=["Polanyi, Karl"]))
    assert links[0].url == "https://archive.org/download/greattransforma00pola/greattransforma00pola.pdf"
    a = open_library.SOURCE.search_authors("polanyi")[0]
    assert a.name == "Polanyi, Karl" and a.years == "1886–1964" and a.id == "OL1A"


def test_open_library_borrowable_is_landing_only(web):
    d = {"docs": [{**OL["docs"][0], "ebook_access": "borrowable"}]}
    web.add("openlibrary.org", lambda r: d)
    links = open_library.SOURCE.oa_links(ExtWork(title="The Great Transformation", source="q"))
    assert [l.kind for l in links] == ["landing"] and links[0].url.endswith("/works/OL45883W")


# ---------------------------------------------------------------- Internet Archive

def test_internet_archive_search_and_file_choice(web):
    web.add("archive.org", lambda r: IA_META if r.url.path.startswith("/metadata/") else IA_SEARCH)
    w = internet_archive.SOURCE.search("great transformation")[0]
    assert w.ids["ia"] == "greattransforma00pola" and w.authors == ["Polanyi, Karl"] and w.year == 1944
    links = internet_archive.SOURCE.oa_links(ExtWork(title="The Great Transformation", source="q"))
    assert links[0].kind == "pdf" and links[0].url == "https://archive.org/download/greattransforma00pola/greattransforma00pola.pdf"


def test_internet_archive_text_fallback_and_restricted(web):
    meta = {"metadata": {"collection": ["americana"]}, "files": [{"name": "x_djvu.txt", "format": "DjVuTXT"}]}
    assert internet_archive.pick_file(meta) == ("x_djvu.txt", "text")
    assert internet_archive.restricted({"metadata": {"access-restricted-item": "true"}})
    assert internet_archive.restricted({"metadata": {"collection": ["inlibrary", "x"]}})
    web.add("archive.org", lambda r: {"metadata": {"access-restricted-item": "true"}, "files": [{"name": "a.pdf"}]}
            if r.url.path.startswith("/metadata/") else IA_SEARCH)
    assert internet_archive.SOURCE.oa_links(ExtWork(title="The Great Transformation", source="q")) == []


# ---------------------------------------------------------------- DOAJ

def test_doaj_parses_search_and_oa(web):
    seen = []
    web.add("doaj.org", lambda r: (seen.append(r), DOAJ)[1])
    w = doaj.SOURCE.search("polanyi commons")[0]
    assert w.doi == "10.1000/doaj.1" and w.year == 2019 and w.venue == "Open Econ Review"
    assert w.oa_url.endswith(".pdf") and w.authors == ["Doe, Jane"]
    assert seen[0].url.raw_path.split(b"?")[0].decode() == "/api/v4/search/articles/polanyi%20commons"
    links = doaj.SOURCE.oa_links(ExtWork(title="", source="q", doi="10.1000/doaj.1"))
    assert sorted(l.kind for l in links) == ["landing", "pdf"]


# ---------------------------------------------------------------- flows

def test_discover_oa_combines_sources_pdfs_first(client, web, monkeypatch):
    monkeypatch.setenv("CANON_CONTACT_EMAIL", "scholar@example.org")
    quiet(web, api_unpaywall_org=lambda r: UNPAYWALL, export_arxiv_org=lambda r: (200, ATOM))
    r = client.post("/api/discover/oa", json={"doi": "10.1000/gt.1944", "title": "Markets, embeddedness and money",
                                                  "ids": {"arxiv": "2101.00001"}})
    assert r.status_code == 200, r.text
    d = r.json()
    urls = [l["url"] for l in d["links"]]
    assert "https://arxiv.org/pdf/2101.00001" in urls and "https://pub.example.org/gt.pdf" in urls
    kinds = [l["kind"] for l in d["links"]]
    assert kinds == sorted(kinds, key=lambda k: k != "pdf")  # every pdf before every landing page
    assert kinds[-1] == "landing" and d["errors"] == {}
    # published version before submitted preprint among the PDFs
    assert urls.index("https://pub.example.org/gt.pdf") < urls.index("https://arxiv.org/pdf/2101.00001")


def test_harvest_by_doi_via_unpaywall_pdf(client, web, monkeypatch):
    monkeypatch.setenv("CANON_CONTACT_EMAIL", "scholar@example.org")
    pdf = tiny_pdf("As Polanyi (1944) argued, markets are embedded in society.")
    quiet(web, api_unpaywall_org=lambda r: {**UNPAYWALL, "oa_locations": [UNPAYWALL["oa_locations"][1]]},
          pub_example_org=lambda r: httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"}))
    r = client.post("/api/harvest", json={"thinker": "Polanyi, Karl", "doi": "10.1000/gt.1944"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["works_added"] == 1 and d["url"] == "https://pub.example.org/gt.pdf"


def test_harvest_takes_internet_archive_text(client, web):
    quiet(web)
    meta = {"metadata": {}, "files": [{"name": "book_djvu.txt", "format": "DjVuTXT"}]}
    web.add("archive.org", lambda r: meta if r.url.path.startswith("/metadata/") else IA_SEARCH)
    web.add("ia.example.org", lambda r: httpx.Response(200, content=b"[[page 1]]\nAs Polanyi (1944) argued, x.\n",
                                                       headers={"content-type": "text/plain"}))
    # archive.org serves the file itself; route the download to the same fake host
    web.add("archive.org", lambda r: meta if r.url.path.startswith("/metadata/") else
            (httpx.Response(200, content=b"[[page 1]]\nAs Polanyi (1944) argued, x.\n", headers={"content-type": "text/plain"})
             if r.url.path.startswith("/download/") else IA_SEARCH))
    r = client.post("/api/harvest", json={"thinker": "Polanyi, Karl", "title": "The Great Transformation", "year": 1944})
    assert r.status_code == 200, r.text
    assert r.json()["works_added"] == 1


def test_arxiv_oa_from_arxiv_doi(web):
    from canon.integrations import registry
    from canon.integrations.base import ExtWork

    seen = []

    def h(r):
        seen.append(dict(r.url.params))
        return httpx.Response(200, content=b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>http://arxiv.org/abs/1706.03762v7</id><title>Attention Is All You Need</title>
<published>2017-06-12T00:00:00Z</published><author><name>Ashish Vaswani</name></author></entry></feed>""")
    web.add("export.arxiv.org", h)
    links = registry()["arxiv"].oa_links(ExtWork(title="", source="q", doi="10.48550/arXiv.1706.03762"))
    assert links and links[0].url == "https://arxiv.org/pdf/1706.03762"
    assert seen[0].get("id_list") == "1706.03762"


def test_harvest_skips_image_only_pdf_for_ocr_text(client, web):
    """A scanned PDF with no text layer is skipped; the item's OCR text is harvested instead."""
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    cv = canvas.Canvas(buf)
    for _ in range(3):
        cv.showPage()  # blank pages: no text layer
    cv.save()
    meta = {"metadata": {"identifier": "leisure00"}, "files": [
        {"name": "leisure00.pdf", "format": "Image Container PDF"}, {"name": "leisure00_djvu.txt", "format": "DjVuTXT"}]}

    def ia(r):
        if r.url.path.startswith("/advancedsearch"):
            return {"response": {"docs": [{"identifier": "leisure00", "title": "The Theory of the Leisure Class",
                                           "creator": "Veblen, Thorstein", "year": "1899", "mediatype": "texts"}]}}
        if r.url.path.startswith("/metadata"):
            return meta
        if r.url.path.endswith(".pdf"):
            return httpx.Response(200, content=buf.getvalue(), headers={"content-type": "application/pdf"})
        return httpx.Response(200, content=b"Conspicuous consumption, as Smith (1776) noted, is old.\\n" * 50,
                              headers={"content-type": "text/plain"})
    web.add("archive.org", ia)
    for host in ("api.openalex.org", "openlibrary.org", "export.arxiv.org", "www.ebi.ac.uk", "doaj.org",
                 "api.crossref.org", "api.semanticscholar.org", "api.datacite.org"):
        web.add(host, lambda r: (404, {}))
    r = client.post("/api/harvest", json={"thinker": "Veblen, Thorstein", "title": "The Theory of the Leisure Class",
                                          "year": 1899})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["works_added"] == 1 and d["url"].endswith("_djvu.txt")
    assert "text layer" in " ".join(d["errors_by_url"].values())
