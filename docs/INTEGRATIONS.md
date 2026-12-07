# Integrations

Canon can talk to free outside services to verify citations, find open-access copies, follow citation
links and enrich people and works. **Every integration is optional.** With none configured, or with
`CANON_OFFLINE=1`, Canon works exactly as before; nothing leaves your machine.

## How they behave

- **Configured from the environment or the Integrations page.** An environment variable always wins over a
  value saved in the UI. Secrets are shown masked.
- **Cached.** Every response is stored in the `http_cache` table (`CANON_CACHE_DAYS`, default 14; "not found"
  for a day), so repeat lookups are free and keep working offline. Clear it from the Integrations page or
  `DELETE /api/integrations/cache`.
- **Rate-limited and polite.** Each service has its own minimum interval between requests; 429 and 5xx
  responses are retried with backoff, honouring `Retry-After`. Set `CANON_CONTACT_EMAIL` to join the
  "polite pools" of OpenAlex, Crossref and Unpaywall (it is sent only in request headers and parameters).
- **Isolated.** One service failing never breaks a search across the others; its error is reported beside
  the results.
- **Switchable.** `CANON_<NAME>_ENABLED=0` turns one service off (for example `CANON_CORE_ENABLED=0`).

## Global settings

| Variable | Default | |
|---|---|---|
| `CANON_OFFLINE` | unset | `1` stops all network calls; cached results still work |
| `CANON_CONTACT_EMAIL` | unset | Your email for polite pools. Required by Unpaywall |
| `CANON_CACHE_DAYS` | `14` | How long cached responses stay fresh |

## API

- `GET /api/integrations`: every service with status (`ready`, `needs_key`, `disabled`, `offline`), capabilities and settings
- `PUT /api/integrations/settings` `{"values": {"KEY": "value" | null}}`: save settings (null clears)
- `POST /api/integrations/{name}/test`: make one small test request
- `DELETE /api/integrations/cache?source=`: clear cached responses
- `GET /api/discover/search?q=&sources=&limit=`: search every source that can, merged by DOI and title. A DOI as `q` does a DOI lookup
- `GET /api/discover/doi/{doi}`: metadata from every source, `verified` when Crossref or DataCite knows the DOI, plus open-access copies
- `GET /api/discover/{source}/works/{id}/citations|references`: follow citation links
- `GET /api/discover/authors?q=`: find people
- `POST /api/discover/oa` `{"doi"?, "title"?, "year"?}`: open-access copies from every OA source
- `GET /api/cited-works/{id}/candidates`, `GET /api/persons/{id}/candidates`: outside records that may match a local one
- `GET|PUT|DELETE /api/links/{person|cited_work|work}/{id}[/{source}]`: links between local records and outside ids
- `POST /api/harvest` `{"thinker": "Surname, Given", "url"? | "doi"? | "title"?, "year"?, "kind"?}`: download an open-access copy into a bundle, where it is searched and extracted like any other text

## Adding a service

Add `backend/canon/integrations/sources/<name>.py` that subclasses `Source` (see `base.py` for capabilities)
and ends with `SOURCE = MySource()`. It is discovered automatically. Make every request through
`self.get_json` / `self.get` so caching, rate limits and offline mode apply. Tests use the `web` fixture in
`tests/conftest.py`; any unmocked request fails the test.

## Services

Setup for each service, by group:

- [Scholarly metadata](integrations/scholarly.md): Semantic Scholar, Crossref, OpenCitations, DataCite, ORCID
- [Open access and catalogues](integrations/open-access.md): Unpaywall, CORE, arXiv, Europe PMC, Open Library, Internet Archive, DOAJ
- [Local services](integrations/local-services.md): GROBID, Ollama, OpenAI-compatible servers
- [Exports, Zotero and the MCP server](integrations/zotero-and-mcp.md)

### OpenAlex

Open catalogue of 250M+ works, authors and citation links. **No key needed.** Search, DOI lookup, citations
and references, authors, open-access locations. Optional `OPENALEX_API_KEY` (free at openalex.org) raises the
daily budget. Sends `mailto` when `CANON_CONTACT_EMAIL` is set.
