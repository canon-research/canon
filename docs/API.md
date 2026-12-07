# Canon Research API (Phase 1)

Base URL: `/api`. All responses JSON. The FastAPI app also serves the built frontend at `/`.

Enums
- `kind` (text type): `article | chapter | book | thesis | magazine | interview | podcast | other`
- `location` (where cited): `in_text | footnote | endnote | reference_list`
- `form` (how cited): `explicit | parenthetical | not_named`
- `engagement`: `central | substantive | supporting | passing | not_assessed` (Phase 1: always `not_assessed`; colour slots exist for Phase 2)

## Corpus
- `GET /api/health` → `{"ok": true, "db": "sqlite"|"postgresql", "llm": {"provider": "anthropic"|"none", "model": str|null}}`
- `GET /api/meta` → `{"demo": bool}`. With `CANON_DEMO=1` the API is read-only: every POST/PUT/PATCH/DELETE returns `403 {"detail": "This is a read-only demo. Install Canon to use your own corpus."}`, `/api/integrations`, `/api/discover/*`, `/api/zotero/*` and `*/candidates` return 403 ("disabled in demo"), and `/api` is limited per IP (default 60/min, then 429 with `Retry-After`).
- `POST /api/ingest/sample` → ingests the bundled sample corpus (idempotent). Returns `IngestReport`.
- `POST /api/ingest/folder` body `{"path": str}` → ingests a corpus folder from the server's disk. Returns `IngestReport`.
- `POST /api/ingest/upload` multipart: `thinker` (str, "Surname, Given"), `files` (one or more .pdf/.txt/.md), optional `title`, `year`, `kind` (applied when one file). Returns `IngestReport`.
- `IngestReport` = `{"thinkers": int, "works_added": int, "works_skipped": int, "events": int, "errors": [str]}`

- `GET /api/thinkers` → `[{"id", "name", "works", "events", "persons", "year_from", "year_to"}]`
- `GET /api/thinkers/{id}` → `ThinkerStats`:
```
{"id","name","works","pages","events","persons","references", // references = reference-list entries
 "unresolved": int,            // events with no person resolved
 "low_confidence": int,        // events with confidence < 0.6
 "year_from","year_to",
 "kinds": {"article": n, ...}, "locations": {"footnote": n, ...}, "forms": {"explicit": n, ...},
 "last_extraction": {"at": iso, "method": "rules"|"rules+llm", "cost_usd": float} | null}
```
- `GET /api/thinkers/{id}/works` → `[{"id","title","year","kind","filename","pages","events","persons"}]`
- `GET /api/works/{id}` → `{"id","thinker_id","thinker","title","year","kind","filename","pages"}`
- `GET /api/works/{id}/pages/{n}` → `{"work_id","page","printed_page": str|null,"text"}` (n is 1-based file page)

## Citation universe
- `GET /api/thinkers/{id}/universe` query: `min_events` (int, default 1), `top` (int, default 60), `year_from`, `year_to` (citing-text years), `kinds`, `locations`, `forms` (comma-separated enums; omitted = all), `self` (bool, default false: drop self-citations), `rank` (`events`|`texts`, default `events`)
```
{"thinker": {"id","name","texts": int},
 "totals": {"persons": int, "events": int, "shown": int},
 "persons": [{"id","name","events","texts","first_year","last_year","works_cited","deepest":"not_assessed",
              "locations": {...}, "forms": {...}}]}
```
## Ledger
- `GET /api/thinkers/{id}/ledger/{person_id}` (same filters as universe)
```
{"thinker": {"id","name"}, "person": {"id","name","variants":[str]},
 "events": int, "places": int, "texts": int,   // places = distinct (work,page)
 "locations": {...}, "forms": {...},
 "cited_works": [{"id","title","year","events","texts","engagement":"not_assessed"}],
 "unattributed_events": int,                   // events not tied to a specific cited work
 "citing_texts": [{"work_id","title","year","kind","events":[
     {"id","page","printed_page","location","form","marker", "snippet", "note_text", "confidence", "method", "cited_work_id", "status"}]}]}
```
`status`: `auto | confirmed | rejected | corrected`. `snippet` is the sentence around the citation; `note_text` is the footnote/endnote text when there is one.

- `PATCH /api/events/{id}` body any of `{"status": "confirmed"|"rejected", "person_name": str, "location", "form"}` → updated event. Setting `person_name` re-resolves the person and sets status `corrected`.

## Search
- `GET /api/search?q=...&thinker_id=&kind=&limit=50` → `{"q","total","results":[{"work_id","title","year","kind","thinker_id","thinker","page","printed_page","snippet"}]}`. `snippet` is HTML-escaped text with `<mark>…</mark>` around hits. Supports phrases in quotes, `OR`, and `-exclusion`.

## Extraction / AI
- `POST /api/thinkers/{id}/extract` body `{"use_llm": bool}` → re-runs extraction for every work of the thinker. With `use_llm` and a configured provider, an LLM verifies low-confidence events and looks for missed citations. Returns `{"events": int, "llm_calls": int, "cost_usd": float, "method": str}`.
- `GET /api/ai/runs` → `[{"id","at","provider","model","purpose","input_tokens","output_tokens","cost_usd","work_id"}]`

## Integrations, exports, Zotero
See [INTEGRATIONS.md](INTEGRATIONS.md) for `/api/integrations`, `/api/discover/*`, `/api/links/*`, `/api/harvest`, and [integrations/zotero-and-mcp.md](integrations/zotero-and-mcp.md) for `/api/thinkers/{id}/export`, `/api/thinkers/{id}/ledger.csv` and `/api/zotero/*`.
