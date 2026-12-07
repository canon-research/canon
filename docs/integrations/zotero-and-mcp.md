# Exports, Zotero and the MCP server

Everything here is optional and works offline except the parts that name an outside service.

## Bibliographic exports (offline)

`GET /api/thinkers/{id}/export?format=bibtex|ris|csljson&scope=held|cited&person_id=`

- `scope=held` (default): the works in the thinker's bundle, authored by the thinker.
- `scope=cited`: the works the thinker cites (cited works reached through non-rejected citation events, authored by the
  cited person). `person_id` limits it to one cited person. Cited works with no title yet are left out.
- Content types: `application/x-bibtex`, `application/x-research-info-systems`,
  `application/vnd.citationstyles.csl+json`; `Content-Disposition: attachment; filename="<thinker>-<scope>.<ext>"`.
- DOIs come from `external_ids` rows with source `doi` (set them with `PUT /api/links/{work|cited_work}/{id}`).
- Citekeys are `surname + year + first title word` (`polanyi1944great`); clashes get `a`, `b`, `c`. BibTeX special
  characters are escaped and titles are double-braced to keep capitalisation.
- Cited works have no known type, so they export as `misc` / `GEN` / `document`.

`GET /api/thinkers/{id}/ledger.csv?person_id=` is the citation ledger as CSV (one row per non-rejected event):
person, citing work and year, page, printed page, location, form, cited work and year, snippet, note text,
confidence, status.

Zotero, Pandoc, Word/LibreOffice plugins and Obsidian all read these files.

## Zotero

### Without an API key

Download the CSL-JSON or RIS export above, then in Zotero use **File → Import…**. To go the other way, export a
collection from Zotero as PDF files plus a folder and use `POST /api/ingest/folder`.

### With the Web API (v3)

Create a key at zotero.org/settings/keys (read access to import; also write access to export). Settings, from the
environment or the Integrations page:

| Variable | |
|---|---|
| `ZOTERO_API_KEY` | secret; the source shows `needs_key` until set |
| `ZOTERO_LIBRARY_TYPE` | `user` (default) or `group` |
| `ZOTERO_LIBRARY_ID` | numeric user id (shown on the keys page) or group id, not a username |
| `ZOTERO_LOCAL` | `1` to use the Zotero 7 desktop app instead (below) |

Requests go to `https://api.zotero.org/{users|groups}/<id>/...` with `Zotero-API-Version: 3` and
`Zotero-API-Key`. Library data is private, so none of it is stored in the shared HTTP cache. `Retry-After` on
429/503 is honoured by the shared client; a `Backoff` header pauses the next request. File downloads send the key
as `Authorization: Bearer` because `/file` redirects to another host and httpx drops that header (but not custom
ones) on a cross-host redirect.

Endpoints:

- `GET /api/zotero/collections` -> `[{key, name, parent, items}]`
- `POST /api/zotero/import {"thinker": "Surname, Given", "collection_key"?, "limit"?, "start"?}`: top-level
  items (not notes or bare attachments) with a stored PDF child attachment (`imported_file` or `imported_url`) are
  downloaded and added to the thinker's bundle with `add_work` (title, year, kind from the Zotero record). The Zotero
  key is stored as `external_ids` (entity `work`, source `zotero`), and known keys are skipped. Items are read in
  pages of 100. `limit` caps new works; the report has `imported`, `skipped_known`, `no_pdf`, `scanned`, `errors`,
  `works`, and `next_start` when `limit` stopped the scan early.
- `POST /api/zotero/export {"thinker_id", "collection_name", "person_id"?}`: pushes the thinker's cited works
  (scope `cited`) as Zotero `document` items into the collection (matched by name, created if missing), 50 per
  request, each with its own 32-character `Zotero-Write-Token`. The DOI goes in Extra. Created keys are stored as
  `external_ids` (entity `cited_work`, source `zotero`), so re-exporting adds only new works.

### Zotero 7 local API (`ZOTERO_LOCAL=1`)

Read-only, no key: Canon uses `http://localhost:23119/api/users/0/...`. In Zotero, turn on Settings → Advanced →
"Allow other applications on this computer to communicate with Zotero". Listing and import work; the app answers
`/file` with a `file://` URL, so Canon reads the PDF from disk (Canon must run on the same machine). Export is
refused (writes need Zotero 10+ and a separate authorisation step that Canon does not implement).

Verified against Zotero's documentation: base URL, headers, paging, write batch limit of 50, write token, local API
behaviour. Not verified against a live library: everything is tested with mocked HTTP only.

## MCP server

Lets Claude Desktop, Claude Code and other MCP clients use your corpus. Install the optional extra:

```
pip install -e "backend[mcp]"
```

Run (stdio): `python -m canon.mcp_server` or `canon-mcp`. It uses the same database as the web app
(`DATABASE_URL`, default `sqlite:///./canon.db` relative to where the client starts it, so set it explicitly in the client config), and works with `mcp` 1.x (`FastMCP`) and 2.x (`MCPServer`).

Claude Code:

```
claude mcp add canon -- python -m canon.mcp_server
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "canon": {
      "command": "python",
      "args": ["-m", "canon.mcp_server"],
      "env": { "CANON_CONTACT_EMAIL": "you@example.org" }
    }
  }
}
```

Use the full path of the Python that has Canon installed if the client does not start in your environment.

Read tools: `list_thinkers`, `thinker_stats`, `list_works`, `read_page(work_id, page)`,
`search_corpus(q, thinker_id?, limit)`, `citation_universe(thinker_id, top, filters...)`,
`citation_ledger(thinker_id, person)` (person id or name), `export_bibliography(thinker_id, format, scope, person?)`,
`discover_works(q)` and `lookup_doi(doi)` (these query the outside services you have configured; nothing is sent
offline).

Write tools are off by default. `CANON_MCP_ALLOW_WRITES=1` adds `confirm_event`, `reject_event` and
`harvest_open_access` (which downloads files). Put it in the client's `env` block only if you want the assistant to
change your ledger.
