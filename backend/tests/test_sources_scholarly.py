"""Scholarly connectors: parsers on realistic payloads, auth/polite params, and the merged API routes."""
from canon.integrations import registry, service

S2_PAPER = {"paperId": "649def34", "title": "The Great Transformation", "year": 1944, "venue": "Beacon Press",
            "abstract": None, "citationCount": 9000, "url": "https://www.semanticscholar.org/paper/649def34",
            "externalIds": {"DOI": "10.1000/GT.1944", "CorpusId": 1234, "ArXiv": "2401.00001", "PubMed": "555"},
            "authors": [{"authorId": "1", "name": "Karl Polanyi"}], "publicationTypes": ["Book"],
            "openAccessPdf": {"url": "https://example.org/gt.pdf"}}
S2_CITATIONS = {"offset": 0, "data": [{"contexts": ["As Polanyi argued, markets are embedded."], "intents": ["background"],
                                       "isInfluential": True, "citingPaper": {**S2_PAPER, "paperId": "c1", "title": "Embeddedness",
                                                                              "year": 1985, "externalIds": {"DOI": "10.1086/228311"}}}]}
CR_WORK = {"message": {"DOI": "10.1000/gt.1944", "type": "book", "title": ["The Great Transformation"],
                       "author": [{"given": "Karl", "family": "Polanyi"}], "issued": {"date-parts": [[1944, 5]]},
                       "container-title": ["Beacon Press Series"], "is-referenced-by-count": 321, "publisher": "Beacon",
                       "URL": "https://doi.org/10.1000/gt.1944", "reference-count": 2,
                       "reference": [{"key": "r1", "DOI": "10.1086/228311", "article-title": "Economic Action", "year": "1985"},
                                     {"key": "r2", "unstructured": "Weber, M. (1922). Wirtschaft und Gesellschaft."}]}}
OA_WORK = {"id": "https://openalex.org/W123", "doi": "https://doi.org/10.1000/gt.1944", "title": "The Great Transformation",
           "publication_year": 1944, "type": "book", "cited_by_count": 400,
           "authorships": [{"author": {"display_name": "Karl Polanyi"}}], "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/555"}}


def test_s2_parsers_and_ids(web):
    web.add("api.semanticscholar.org", lambda r: {"data": [S2_PAPER]})
    [w] = registry()["semantic_scholar"].search("polanyi", 5)
    assert w.doi == "10.1000/gt.1944" and w.authors == ["Polanyi, Karl"] and w.kind == "book" and w.year == 1944
    assert w.ids["arxiv"] == "2401.00001" and w.ids["pmid"] == "555" and w.ids["corpusid"] == "1234"
    assert w.ids["semantic_scholar"] == "649def34" and w.oa_url.endswith("gt.pdf")


def test_s2_author_parse(web):
    web.add("api.semanticscholar.org", lambda r: {"data": [{"authorId": "9", "name": "Karl Polanyi", "affiliations": ["Columbia"],
                                                            "paperCount": 5, "citationCount": 10, "externalIds": {"ORCID": "0000-0001-2345-6789"}}]})
    [a] = registry()["semantic_scholar"].search_authors("polanyi")
    assert a.name == "Polanyi, Karl" and a.orcid == "0000-0001-2345-6789" and a.affiliation == "Columbia"


def test_s2_key_header_only_when_set(web, monkeypatch):
    web.add("api.semanticscholar.org", lambda r: {"data": []})
    s2 = registry()["semantic_scholar"]
    s2.search("a")
    assert "x-api-key" not in web.calls[-1].headers
    monkeypatch.setenv("SEMANTIC_SCHOLAR_API_KEY", "k-secret")
    s2.search("b")
    assert web.calls[-1].headers["x-api-key"] == "k-secret"


def test_crossref_parse_and_references(web):
    web.add("api.crossref.org", lambda r: CR_WORK)
    cr = registry()["crossref"]
    w = cr.by_doi("10.1000/gt.1944")
    assert w.authors == ["Polanyi, Karl"] and w.year == 1944 and w.kind == "book" and w.cited_by_count == 321
    assert w.venue == "Beacon Press Series"
    refs = cr.references("10.1000/gt.1944")
    assert refs[0].doi == "10.1086/228311" and refs[0].title == "Economic Action" and refs[0].year == 1985
    assert refs[1].doi is None and refs[1].title.startswith("Weber, M.")


def test_crossref_search_and_mailto(web, monkeypatch):
    web.add("api.crossref.org", lambda r: {"message": {"items": [CR_WORK["message"]]}})
    cr = registry()["crossref"]
    [w] = cr.search("great transformation")
    assert w.doi == "10.1000/gt.1944"
    assert "mailto" not in web.calls[-1].url.params and web.calls[-1].url.params["query.bibliographic"]
    monkeypatch.setenv("CANON_CONTACT_EMAIL", "me@example.org")
    cr.search("another query")
    assert web.calls[-1].url.params["mailto"] == "me@example.org"


def test_opencitations_parse_and_token(web, monkeypatch):
    rows = [{"oci": "06101-0610", "citing": "omid:br/0612 doi:10.1086/228311 pmid:777", "cited": "omid:br/0613 doi:10.1000/gt.1944",
             "creation": "1985-11", "timespan": "P41Y", "journal_sc": "no", "author_sc": "yes"}]
    web.add("api.opencitations.net", lambda r: rows)
    oc = registry()["opencitations"]
    [w] = oc.citations("10.1000/GT.1944")
    assert w.doi == "10.1086/228311" and w.title == "" and w.ids["omid"] == "br/0612" and w.ids["pmid"] == "777"
    assert w.extra["author_self_citation"] is True and w.extra["timespan"] == "P41Y" and w.extra["citation_year"] == 1985
    assert "authorization" not in web.calls[-1].headers and web.calls[-1].url.path.endswith("/citations/doi:10.1000/gt.1944")
    monkeypatch.setenv("OPENCITATIONS_ACCESS_TOKEN", "tok")
    [r] = oc.references("10.1086/228311")
    assert r.doi == "10.1000/gt.1944" and web.calls[-1].headers["authorization"] == "tok"


def test_datacite_parse(web):
    item = {"id": "10.5281/zenodo.1", "attributes": {"doi": "10.5281/zenodo.1", "titles": [{"title": "Polanyi corpus"}],
            "creators": [{"name": "Polanyi, Karl", "givenName": "Karl", "familyName": "Polanyi"}], "publicationYear": 2020,
            "publisher": "Zenodo", "types": {"resourceTypeGeneral": "Dataset"}, "url": "https://zenodo.org/record/1",
            "descriptions": [{"description": "Texts.", "descriptionType": "Abstract"}], "citationCount": 3}}
    web.add("api.datacite.org", lambda r: {"data": item if "/dois/10." in r.url.path else [item]})
    dc = registry()["datacite"]
    w = dc.by_doi("10.5281/zenodo.1")
    assert w.kind == "dataset" and w.authors == ["Polanyi, Karl"] and w.venue == "Zenodo" and w.abstract == "Texts."
    assert dc.search("polanyi")[0].year == 2020


def test_orcid_parse(web):
    def h(r):
        if r.url.path.endswith("/works"):
            return {"group": [{"work-summary": [{"put-code": 5, "title": {"title": {"value": "Economic Action"}}, "type": "journal-article",
                    "journal-title": {"value": "AJS"}, "publication-date": {"year": {"value": "1985"}},
                    "external-ids": {"external-id": [{"external-id-type": "doi", "external-id-value": "10.1086/228311"}]}}]}]}
        return {"expanded-result": [{"orcid-id": "0000-0001-2345-6789", "given-names": "Karl", "family-names": "Polanyi",
                                     "institution-name": ["Columbia University"]}], "num-found": 1}
    web.add("pub.orcid.org", h)
    o = registry()["orcid"]
    [a] = o.search_authors("polanyi")
    assert a.name == "Polanyi, Karl" and a.orcid == "0000-0001-2345-6789" and a.affiliation == "Columbia University"
    assert web.calls[-1].headers["accept"] == "application/json"
    [w] = o.author_works(a.orcid)
    assert w.doi == "10.1086/228311" and w.year == 1985 and w.kind == "article" and w.venue == "AJS"


def _mock_all_doi_hosts(web, crossref=True):
    web.add("api.crossref.org", lambda r: CR_WORK if crossref else (404, {}))
    web.add("api.openalex.org", lambda r: OA_WORK)
    web.add("api.semanticscholar.org", lambda r: (404, {}))
    web.add("api.datacite.org", lambda r: (404, {}))


def test_api_doi_verified_and_merged(client, web):
    _mock_all_doi_hosts(web)
    d = client.get("/api/discover/doi/10.1000/gt.1944").json()
    assert d["verified"] is True and {"crossref", "openalex"} <= set(d["found_in"])
    ids = d["work"]["ids"]
    assert ids["crossref"] == "10.1000/gt.1944" and ids["openalex"] == "W123" and ids["pmid"] == "555"


def test_api_doi_not_verified_without_registry(client, web):
    _mock_all_doi_hosts(web, crossref=False)
    d = client.get("/api/discover/doi/10.1000/gt.1944").json()
    assert d["verified"] is False and d["found_in"] == ["openalex"]


def test_api_s2_citations_expose_influence(client, web):
    web.add("api.semanticscholar.org", lambda r: S2_CITATIONS)
    d = client.get("/api/discover/semantic_scholar/works/649def34/citations").json()
    [w] = d["results"]
    assert w["extra"]["is_influential"] is True and w["extra"]["contexts"][0].startswith("As Polanyi")
    assert w["extra"]["intents"] == ["background"] and w["doi"] == "10.1086/228311"
    assert "citingPaper.title" in web.calls[-1].url.params["fields"]
