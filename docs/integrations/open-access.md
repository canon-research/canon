# Open-access and catalogue services

These feed `POST /api/discover/oa` and `POST /api/harvest`: given a DOI or a title, Canon asks every usable
source for a free full text and downloads the best PDF (or plain text) into a thinker's bundle. All are optional.
Global rules (cache, rate limits, offline mode, `CANON_<NAME>_ENABLED=0`) are in `docs/INTEGRATIONS.md`.

### Unpaywall

Finds legal free copies of a DOI (publisher OA, repositories, preprints). **No key, but it requires an email:**
it stays off until `CANON_CONTACT_EMAIL` is set, and the email is sent as the `email` parameter. Limit: 100,000
calls a day. Gives metadata by DOI and every `oa_location` (PDF links first, with version and licence).

### CORE

Aggregator of open repositories with hosted full texts. **Free key required:** register at
https://core.ac.uk/services/api, then set `CORE_API_KEY` (sent as a Bearer token). The free tier is small, so
requests are spaced 6 seconds apart. Gives search and OA links (`downloadUrl`) by DOI or title.

### arXiv

Preprints (physics, maths, CS, economics, quantitative fields). **No key.** Atom feed at
export.arxiv.org; arXiv's terms ask for no more than one request per 3 seconds, which Canon obeys. Gives search
and PDFs, matched by arXiv id, DOI or close title.

### Europe PMC

Biomedical and life-science literature plus preprints. **No key.** Gives search, DOI lookup, open full-text links
(PDF preferred) and citation/reference graphs by PubMed id (`/api/discover/europe_pmc/works/123456/citations`).
No published hard limit; Canon keeps to about 5 requests a second.

### Open Library

Book catalogue; important for humanities citations. **No key.** Gives search (kind `book`, with OLID, ISBN and
Internet Archive ids), author search, and OA links: a public-domain scan becomes a PDF link, borrowable books a
landing page only. About 1 request a second; `CANON_CONTACT_EMAIL` goes into the User-Agent.

### Internet Archive

Scanned books and texts. **No key.** Searches `mediatype:texts`, then reads each item's metadata to pick a PDF,
or the OCR text (`_djvu.txt`) when there is none; harvest accepts both. Lending-only and access-restricted items
are skipped. About 1 request a second.

### DOAJ

Directory of Open Access Journals; article search with full-text links. **No key.** Limit about 2 requests a
second. Uses API v4 (`https://doaj.org/api/v4/search/articles/{query}`); the docs page shows unversioned paths,
so the version prefix is the one thing to check if DOAJ changes its API.
