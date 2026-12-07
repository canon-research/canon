# Memos, analyses and writing support

DESIGN.md section 3.10. A **memo** is a Markdown note, analysis, essay or outline that belongs to a project, can be attached
to the things it is about, keeps a version for every save, and exports with a formatted bibliography.

Where: the **Memos** page (Writing section, `#/memos`, detail `#/memos/<id>`), the **Memos** tab on every thinker page, and a
`PairMemos` component for the Memos tab of a pair of thinkers.
Code: `backend/canon/features/memos/`, `frontend/src/features/memos/`.

## Memos and versions

- Fields: title, Markdown body, kind (`memo`, `analysis`, `essay`, `outline`), pinned, and whether the current text is AI
  written (with model and cost).
- **Attachments** tie a memo to a cited work (`citation`), a citation `event`, a `person`, a held `work`, a `thinker`, a
  `hypothesis`, a `school` or a `pair` of thinkers. The page filters by kind and by attachment.
- **Versions.** Every save that changes the title or text, every generated draft and every restore writes a `MemoVersion` (with
  source, model, cost and note). The Versions tab lists them with lines added and removed and shows a unified diff
  against the previous version. **Restore** makes an old version current by writing a new one, so nothing is lost.
- The editor is a textarea with a live preview. The preview uses a small built-in Markdown renderer (headings, bold,
  italics, nested lists, quotes, code, http(s) links; raw HTML is never interpreted).
- **Citation tokens.** Text cites held works as `[@w12, p. 43]` (work id, printed page) and cited works as `[@c5]`. The
  preview shows them as author-date citations; exports swap them for the chosen style.

## Generators

Every generator builds a structured draft from your data by rules, so it works with no AI provider and in the demo. When a
provider is configured the same facts go to `ai.run` (judgment model) to be written up; the text is then flagged as AI
written everywhere (banner, tag in lists, version history with model and cost, and a note at the top of exports). A human
edit clears the flag from the current text; the AI version stays in the history.

| generator | endpoint | what it does |
|---|---|---|
| Author analysis (the CITES essay) | `POST /api/memos/generate/author-analysis` | Overview, whom the thinker cites most, deepest engagements, over time, where citations sit, overlap with other project thinkers. One memo per thinker; each run adds a version. |
| Pair memo | `POST /api/memos/generate/pair` | Shared and distinctive cited people and works for two thinkers, computed from citation events (self-citations left out, Jaccard overlaps, cross-citation counts). One memo per pair; each run adds a version. |
| Outline from evidence | `POST /api/memos/generate/outline` | From a hypothesis' evidence, or chosen `event_ids` and `passages`: a numbered outline with citations. |
| Ask about this author | `POST /api/memos/ask` | Retrieves the closest passages in the thinker's texts (same retrieval as claim tests) and answers with citations. Fallback: the top passages with an extractive answer. `save: true` stores the exchange as a memo. |

**Engagement hook.** The author analysis uses engagement judgments when the engagement feature is installed. It calls
`canon.features.engagement.levels_for_thinker(db, project_id, thinker_id)`, expected to return `{person_id: level label}`;
the import is lazy and guarded, and when the module or function is missing (or fails) the essay ranks works by citation
counts instead.

## Exports

`GET /api/memos/{id}/export?format=markdown|latex|bibtex&style=chicago|apa|mla` (and the same on
`/api/hypotheses/{id}/export`) returns `{filename, mime, content, bib, references}`; the UI downloads it.

- **Markdown**: tokens become in-text citations; a References section in the chosen style follows.
- **LaTeX**: a complete `.tex` with `\cite[p. 43]{key}`, a `thebibliography` formatted in the chosen style (so it compiles
  without a BibTeX run), and a generated `references.bib`. Text is escaped properly (`& % $ # _ { } ~ ^ \`); headings, lists,
  quotes, code, emphasis and links are converted.
- **BibTeX**: every work the text cites, with stable keys (`polanyi1944great`), reusing `canon.exports`.
- **Zotero**: `POST /api/memos/{id}/zotero` (and for hypotheses) adds the cited works to a collection through the existing
  integration (`canon.zotero`), each work once. The button only appears when Zotero is configured with a write key
  (`GET /api/memos/export-options` reports it).
- **Styles** (`styles.py`): Chicago author-date 17th ed., APA 7 and MLA 9, for entries and in-text citations, with a, b, c
  suffixes for same author and year. Canon holds no journal, publisher or place for a work, so entries have what it
  knows: author, year, title and kind (a book title in italics; other titles in quotes; the kind of a cited work is
  inferred from how the notes print it). Add venue details in Zotero if a publisher needs them.

## Data and portability

Tables `memos`, `memo_attachments`, `memo_versions`, all project-scoped. Project export carries memos with their versions
and attachments; citation tokens are rewritten to portable keys (work `sha256`, cited work key) and mapped back on import,
and attachments to things the destination does not hold are dropped with a warning.

## Demo

`seed_demo` adds an author analysis for Thornfield, a pair memo for Thornfield and Okafor, and an outline from the first
hypothesis, all made by the rule-based generators. The demo shows them with versions and Markdown, LaTeX and BibTeX exports
in Chicago style; writing, generating and Zotero are hidden.
