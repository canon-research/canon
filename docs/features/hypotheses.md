# Hypotheses and claim tracking

DESIGN.md section 3.8. A **hypothesis** is a claim you are testing. You link evidence to it, mark each piece as
supporting, weakening, contradicting or irrelevant, and Canon keeps the history of how your statement, status and
confidence changed. It can also test a claim against the project's texts and show how well the passages fit it.

Where: the **Hypotheses** page (Writing section, route `#/hypotheses`, detail `#/hypotheses/<id>`).
Code: `backend/canon/features/hypotheses/`, `frontend/src/features/hypotheses/`.

## What you can do

- **Create and edit** a hypothesis: title, statement, status (`open`, `supported`, `weakened`, `rejected`, `parked`),
  your confidence (0 to 1, always set by you, never computed) and tags.
- **Revision history.** Every change of statement, status or confidence writes a revision with an optional note. Title and
  tag edits do not. The history timeline shows what changed between revisions.
- **Evidence links.** A link points at a citation event, a page of a held text, a quoted passage (text plus work and page),
  or a memo, and carries a stance (`support`, `weaken`, `contradict`, `irrelevant`), a note, and who added it (`human`,
  or `ai` when you accepted a suggestion from a claim test). Links are grouped by stance and show page links that open
  the reader. The list view and the detail view count links by stance.
- **Test against the corpus.** See below.
- **Draft an outline** from the evidence (see the memos doc) and **export** the hypothesis (Markdown, LaTeX, BibTeX, Zotero,
  in Chicago, APA or MLA style).

## Testing a claim against the corpus

`POST /api/hypotheses/{id}/test` (or `POST /api/claims/test` for a free claim that is not a hypothesis yet):

1. **Retrieve.** Key terms are taken from the claim. Pages of the project's thinkers' held texts are found by full-text
   search (`canon.search.search` with `thinker_ids`) and by embedding similarity over page chunks (`canon.embed`, kind
   `chunk`, vectors computed lazily and stored). The two rankings are merged by reciprocal-rank fusion. Similarity
   hits below a noise floor are dropped, so a claim that matches nothing returns nothing.
2. **Judge each passage.** The best-matching sentences of each page (without footnotes) go to `ai.run` in one bulk JSON
   call, which returns a stance and a one-line reason per passage. Without an AI provider (or in the demo) a rule-based
   judge runs instead: it counts how many of the claim's key terms the best sentence covers, treats denial cues
   ("rejected", "myth", "contrary to") or contrast and negation cues ("not", "however", "rather than", "but") within five
   words of a shared term as contradict or weaken, strong overlap as support, and weak overlap as irrelevant. Passages the
   model skips are judged by the rules and marked as such.
3. **Summarise.** A judgment-model paragraph says how well the claim fits (fallback: a counts-based sentence).

Every result is labelled: each passage says "rule-based judgment" or "AI judgment", and the summary and classification carry
the `AiMetaTag` with model and cost. Each run is stored as a `ClaimTest` and can be reopened from the hypothesis.
**Add as evidence** adds one passage with the suggested stance (or one you pick). **Send all relevant passages to the
Review queue** creates `hypotheses.add_evidence` proposals through `canon.features.queue`, so under Autopilot they apply
at once and any of them can be undone.

## API

All endpoints use the current project. A hypothesis, link or test of another project answers 404.

| endpoint | purpose |
|---|---|
| `GET/POST /api/hypotheses` | list (with evidence counts by stance) / create |
| `GET/PATCH/DELETE /api/hypotheses/{id}` | detail with revisions, links, test runs / edit (`note` goes on the new revision) / delete |
| `POST /api/hypotheses/{id}/evidence` | add a link: `target_type` `event` (`target_id`), `page` or `passage` (`work_id`, `page`, `quote`), `memo` (`target_id`) |
| `PATCH/DELETE /api/evidence/{id}` | change stance or note / remove |
| `POST /api/hypotheses/{id}/test`, `POST /api/claims/test` | run a test (`claim`, `thinker_ids`, `limit`, `use_ai`) |
| `GET /api/claim-tests`, `GET/DELETE /api/claim-tests/{id}` | revisit stored runs |
| `POST /api/claim-tests/{id}/propose` | queue passages as evidence proposals |
| `GET /api/hypotheses/{id}/export?format=markdown\|latex\|bibtex&style=chicago\|apa\|mla` | export (see the memos doc) |
| `POST /api/hypotheses/{id}/zotero` | send the cited works to Zotero |

## Data

`hypotheses`, `hypothesis_revisions`, `evidence_links`, `claim_tests`, all keyed to the project (links and revisions through
their hypothesis). Project export and import carry hypotheses with revisions, evidence (events by `ext_key`, pages by work
`sha256` and page number) and stored test runs. Links to memos travel with the memos. Links to texts or events the
destination install does not hold are dropped, with a warning in the import report.

## Demo

`seed_demo` adds two hypotheses about the sample corpus, each with a stored test run made by the rule-based path, up to five
evidence links taken from it, and a second revision. The demo page is read-only: write controls are hidden.

## Limits

The rule-based judge is a vocabulary heuristic: it finds passages that talk about the same things and notices contrast or
denial words, not whether an argument really supports a claim. Treat its judgments as a reading list. The built-in
embeddings match wording, not meaning; set up Ollama embeddings (see ARCHITECTURE.md) for semantic matches.
