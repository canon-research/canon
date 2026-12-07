# Architecture

Canon is one Python service (FastAPI + SQLAlchemy, SQLite by default, Postgres optional) that serves a React app.
Everything runs on your own machine unless you point it at outside services.

```
backend/canon/
  api.py              corpus, universe, ledger, search, extraction (Phase 1 core)
  models.py           core tables: persons, thinkers, works, chunks, citation events, AI runs, settings
  ai.py               the one door for AI steps: provider choice, rule-based fallback, cost log, spending caps
  embed.py            embeddings: built-in hashed vectors, or Ollama / OpenAI-compatible models
  portable.py         stable keys for exporting and importing projects between installs
  integrations/       outside services (OpenAlex, Crossref, Ollama…), see INTEGRATIONS.md
  routes/             routers for integrations, exports, Zotero
  features/           one package per feature, discovered automatically (below)
frontend/src/
  App.tsx             shell: sidebar, project switcher, routing
  features/registry.tsx   every page and extra thinker tab is listed here
  features/<name>/    one folder per feature: its pages, API client, styles
```

## Projects scope everything

A **project** (`features/projects`) is the unit of work. It has a set of thinkers and owns everything built on them:
engagement judgments, schools, hypotheses, memos, saved views, triage runs, cohorts, bundles, comments.

The corpus is shared. Held texts, persons and citation events belong to the install, so a thinker can sit in several
projects and duplicating a project copies no texts.

The browser sends the current project in the `X-Canon-Project` header (`?project=<id>` also works). Server code gets
it with the `current_project` dependency:

```python
from canon.features.projects import Project, current_project, thinker_ids, require_thinker

@router.get("/api/schools")
def schools(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    ...  # filter by project.id
```

## Feature packages

Each subpackage of `canon/features/` is imported at start-up. A package can define:

| name | what it does |
|---|---|
| `router` | a FastAPI `APIRouter`, mounted automatically |
| `ORDER` | hook order, lower first (projects 0, queue 5, default 100) |
| `export_project(db, project_id) -> dict` | the feature's part of a project export (use `portable.Refs` for ids) |
| `import_project(db, project_id, data, ctx)` | restore it (`ctx` is a `portable.ImportCtx` that maps keys back to ids) |
| `seed_demo(db, project_id)` | example content for the read-only demo, made without AI or network |
| `static_paths(db, project_id) -> list[str]` | GET paths (with exact query strings) the static demo must serve |
| `on_project_created(db, pid)` / `on_project_deleted(db, pid)` | lifecycle hooks |

Models defined in a feature register on `canon.db.Base`, so `init_db` creates their tables. New features add new
tables; they don't alter existing ones, so an older database upgrades by simply starting the new version.

## AI: Claude or a local model, never required

All AI work goes through `canon.ai.run`:

```python
from canon import ai

res = ai.run(db, "engagement.classify", SYSTEM, prompt, as_json=True,
             fallback=lambda: rule_based_answer(...), budget=ai.Budget(cap_usd=5))
res.data, res.method   # "llm" or "heuristic"
res.as_dict()          # {"method", "provider", "model", "cost_usd", "note"} — return it so the UI can label the answer
```

- The provider is whatever is configured: Claude (`ANTHROPIC_API_KEY`), Ollama, or any OpenAI-compatible local
  server (LM Studio, llama.cpp, vLLM). See `llm.py` and the Integrations page.
- With no provider (or in the demo, or when a call fails) the `fallback` runs, so every feature works for free.
- Every call is logged in `ai_runs` with tokens and cost. `Budget` refuses a call that would pass the cap.
- `ai.status()` (`GET /api/ai/status`) tells the UI what is active and whether it costs money.

## Changes made by AI wait for approval

AI steps never write to your data directly. They create **proposals** (`features/queue`):

```python
from canon.features.queue import register, propose

register("schools.add_member", apply_fn, undo_fn, label="Add a member to a school")
propose(db, project, "schools.add_member", "Add Polanyi to Substantivists", payload, source=res.label, detail=why)
```

With Autopilot off (the default) proposals wait in the **Review queue**. With Autopilot on they apply at once and stay
listed, so each one can be undone.

## Embeddings

`canon.embed` stores vectors per (kind, ref id, model). The default model is built in and free: hashed word and
word-pair features, which match wording rather than meaning. Set `CANON_EMBED_PROVIDER=ollama` (with
`ollama pull nomic-embed-text`) for semantic vectors. `embed.ensure(db, kind, [(id, text)])` computes missing vectors
lazily; `embed.rank(query_vec, vectors)` and `embed.kmeans(...)` do the rest.

## Frontend

`frontend/src/features/registry.tsx` lists every page (`ROUTES`, shown in the sidebar by section) and every extra
thinker tab (`THINKER_TABS`). Feature code lives in `frontend/src/features/<name>/` with its own API client (built on
`req` from `api.ts`, which adds the project header) and its own CSS file. Shared helpers are in `features/ui.tsx`:
`useLoad`, `useAction`, `AiMetaTag`, `StarButton`, `SaveViewButton`, `Empty`, `Bar`.

## The static demo

`scripts/build-static-demo.sh` builds the demo database from `sample_corpus/`, runs every feature's `seed_demo`, then
saves every GET response the app needs as JSON (`backend/scripts/build_static_demo.py`, including each feature's
`static_paths`). The app is built with `VITE_STATIC_DEMO=1`, which answers GET requests from those files and refuses
everything else. The result is plain files, deployed to Cloudflare Pages.
