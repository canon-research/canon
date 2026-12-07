# Scholarly metadata connectors

All optional. Canon works fully offline without them; with `CANON_OFFLINE=1` only cached responses are used.
Set keys by environment variable or on the Integrations page. Contact email for polite pools: `CANON_CONTACT_EMAIL`.

### Semantic Scholar
Papers, authors and citation edges. Its edges carry `contexts` (citing sentences), `intents` and `is_influential`
(in each work's `extra`), which no other source gives. Capabilities: search, doi, citations, references, authors, author_works.
- Key: optional. Free at https://www.semanticscholar.org/product/api. Env: `SEMANTIC_SCHOLAR_API_KEY` (sent as `x-api-key`).
- Limits: keyless requests share a low pool; Canon spaces requests 1.1 s apart.

### Crossref
Authority for "this DOI is real" (journal articles, books, chapters). Search, DOI lookup, and `references` from the
publisher-deposited reference list (structured entries with a DOI, or unstructured strings as titles). Some publishers deposit none.
- Key: none. Setting `CANON_CONTACT_EMAIL` adds `mailto` and uses the faster polite pool.
- Limits: polite pool is roughly 10 requests/s; Canon uses 0.1 s spacing.

### OpenCitations
Open DOI-to-DOI citation index (Index API v2). Capabilities: citations, references (work id is a DOI).
Results hold only identifiers: works come back with a DOI, an empty title and `extra` (creation date, timespan,
journal/author self-citation flags). Resolve titles through Crossref.
- Key: optional access token, free at https://opencitations.net/accesstoken. Env: `OPENCITATIONS_ACCESS_TOKEN` (`authorization` header).
- Limits: generous but unpublished per-IP limits; Canon spaces requests 0.5 s.

### DataCite
DOIs for datasets, theses, preprints and repository records (Zenodo, figshare, institutional repositories).
Capabilities: search, doi. A DataCite hit counts as a verified DOI.
- Key: none. Limits: no published hard limit; Canon spaces requests 0.2 s.

### ORCID
Public API for researcher identifiers. Capabilities: authors (expanded search), author_works (`/{orcid}/works`).
Useful to disambiguate people with the same name.
- Key: none for public reads. Limits: public API allows about 24 requests/s; Canon spaces 0.1 s.

## Verification note
Payload shapes were written from the services' documented response formats and covered by mocked tests only; the
connectors have not been exercised against the live services.
