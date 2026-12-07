# Secondary literature (research triage)

DESIGN.md section 3.6. Find the papers that cite the works of the people, schools or collections you care about, rank
them, check the evidence, judge them against a research question, keep the good ones, harvest them into your corpus,
and watch for new ones.

Page: **Analysis > Secondary literature** (`#/triage`). Thinker tab: **Coverage**. Code:
`backend/canon/features/triage/`, `frontend/src/features/triage/`.

## Two tiers

| tier | what it is | where it lives |
|---|---|---|
| **Held** | texts whose full text is in your corpus | `works`, `chunks`, `citation_events` |
| **Known** | a citation graph harvested from OpenAlex: a person's works, and the papers that cite them | `known_works`, `external_papers`, `paper_cites` |

Every view labels a paper "held" (In DB) or "external". The known graph is shared by the whole install, like the corpus.
Runs, collections, watches and harvest jobs belong to a project.

The held corpus is itself a source of papers: each held text of any thinker is a paper, and its citation events say
which people and works it cites. Triage therefore works fully offline on the sample corpus.

## Triage runs

`POST /api/triage/runs {entities, min_entities, mode}`. The first entity is the seed. An entity is:

- `{kind: "person", id}`: a person (thinkers are persons; `kind: "thinker"` with a thinker id also works),
- `{kind: "school", id, cone}`: a school, via `canon.features.schools.cone_person_ids(db, project_id, school_id, cone)`
  (optional: when the schools feature is absent, the school tab says so and the API returns 400),
- `{kind: "topic", id}`: a collection; a work counts when its normalised title matches a member of the collection.

For each paper and entity: **works** = distinct works of that entity the paper cites; **cites** = citations of them.

| column | meaning |
|---|---|
| Distribution | works cited per entity (stacked bar) |
| Balance % | normalised entropy of the distribution over all entities; 100 = perfectly even, 0 = one entity only |
| MinW | fewest works cited from any one entity (0 when some entity is not cited) |
| Think. / Wrks / Cites | distinct people cited / distinct works cited / citations |
| breadth | how many entities the paper cites at least once |

Mode **Show all** keeps breadth >= Min Entities; **Strict** ("cite all of them") keeps breadth == number of entities.
Ranking: breadth, then MinW, then balance, then works, then cites. A thinker's own text never counts as citing
themselves, and an outside paper does not count as citing its own author (matched by surname and first initial).
At most 20,000 rows are kept. The result is cached in `triage_runs` (params, results, `computed_at`, duration);
`POST /runs/{id}/recompute` recomputes it. `GET /runs/{id}?show=all|in_db|external&q=&limit=` filters server side.
`GET /runs/{id}/papers/{ref}` returns the evidence: one card per entity listing the exact works the paper cites.

Papers are referenced as `h<work id>` (held) or `x<external paper id>`.

The UI has a **List** view and a **Coverage matrix** (breadth histogram, rows grouped by breadth, heat-shaded
column per entity, multi-key sort by clicking entity headers), **Profile Authors**, and expandable rows.

## Research question

`POST /runs/{id}/relevance {question, scope, judge, judge_top, use_ai, budget_usd, threshold, park_collection_id|park_name}`.

1. Embeds the question and the top `scope` papers (title plus abstract; for held texts, title plus the first two
   pages) with `canon.embed` and stores cosine similarity as Relev. (0 to 100). With the built-in hashed vectors this
   matches wording; with Ollama embeddings it is semantic.
2. Optionally has an AI model judge the best `judge_top` papers (`ai.run`, bulk model, batches of 10, JSON
   `{id, relevant, score, reason}`) within `budget_usd`. When AI is unavailable, the budget is used up, or an answer
   is unusable, the rule-based fallback applies: relevant when similarity >= `threshold`. Results carry the `ai`
   meta so the UI labels them.
3. Auto-park: relevant papers go into a collection **through the review queue** (kind `triage.park`, undoable), as
   for every AI-made change. With Autopilot on it applies at once.

## Collections

Named sets of papers (`/api/triage/collections`). Create, add, remove, delete, and use as an entity. "Save to
collection" saves the ticked papers, or every paper in the current view. One-click **Harvest** on an external paper
(`POST /papers/{ref}/harvest {thinker}`) calls the existing `canon.harvest.harvest_into` (open-access PDF found via
DOI or title, added to the chosen thinker, who joins the project).

## Coverage and harvest jobs

Thinker tab **Coverage**: known works, works whose citing papers are harvested, citations harvested against the
count OpenAlex reports, how many known works are held, last harvest time, the job and its progress.

`POST /coverage/thinker/{id}/harvest {max_works}` queues a `HarvestJob`; one background thread runs queued jobs one at
a time. A job resolves the person's OpenAlex author id (the saved `ExternalId` link, else the best
`search_authors` match, then saved as a link), lists the author's works (flagging those held by normalised title and
year), then fetches the papers citing the most cited `max_works` of them, writing progress as it goes.
`GET /jobs`, `POST /jobs/{id}/cancel`. Jobs left running by a restart are queued again at start-up. All network
access goes through `canon.integrations`; harvesting is refused when `CANON_OFFLINE` is set and in the demo.

## Citation watches

A watch (person or school, weekly / monthly / quarterly) counts new papers citing the person's known works.
`POST /watches/{id}/check` asks OpenAlex for citing works published since the last check (`from_publication_date`),
stores new ones as external papers, and adds the not-yet-seen ones to `new_count`; `POST /watches/{id}/seen` resets it.
A scheduler thread, started by the router's `on_startup`, checks due watches hourly. It does not start in tests, in
the demo, when offline, or when `CANON_WATCHES=0`. A watch needs a harvest first (it checks the known works).

## Portability and demo

Export/import carries runs (as parameters; recomputed on import), collections (held texts by SHA-256, outside papers
by their metadata) and watches. The harvested graph itself is install data and is not exported.
`seed_demo` makes one saved run over the four sample thinkers (held texts only) with a scored research question, a
reading-list collection and one never-checked watch. The static demo serves those GETs (`static_paths`); write
controls and harvesting are hidden.

## Tests

`backend/tests/test_triage.py`: runs and evidence, strict mode, balance, self-citation, harvest with OpenAlex mocked
through the `web` fixture, jobs (cancel, failure, offline), collections and project scoping, relevance (rule-based
and AI with a budget), parking through the queue, one-click harvest, watches, scheduler, export/import, `seed_demo`.
