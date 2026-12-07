# Semantic & conceptual layer

Code: `backend/canon/features/semantic/`, `frontend/src/features/semantic/`. Implements DESIGN.md section 3.9 and the
"Top concepts", "In their own works" and "Debates" parts of the author profile.

## What it does

- **Index.** Pages (`chunk`) are split into paragraphs stored in the `passages` table (chunk, index, text, character
  offsets). Vectors, via `canon.embed`, exist for chunks, passages, works (mean of their chunks) and thinker voices
  (mean of their works). `POST /api/semantic/index` builds or refreshes it; `GET /api/semantic/status` reports
  indexed/total per kind and the active model. Search, clusters, voices, concepts and the Ideas tab index missing
  items lazily. The page shows the model and, for the built-in hashed embedder, a note that scores follow shared wording.
- **Conceptual search.** `GET /api/semantic/search?q=&anchor=&weight=&thinkers=&year_from=&year_to=&kinds=&limit=`.
  `anchor` (a thinker id) blends the query vector with that thinker's voice ("the way X does"); the anchor's own passages
  are left out unless `exclude_anchor=false`. Results are passages with work, year, page, printed page, cosine score and
  the best-matching sentence. `GET /api/semantic/passages/{id}/similar` is "more like this".
  `preset=<slug>` runs a named example search or a concept (file-safe query for the static demo).
- **Clusters.** `GET /api/semantic/clusters?level=works|passages&k=` runs spherical k-means (default k by a square-root
  rule), labels each cluster with distinguishing terms (tf-idf inside the cluster against the rest), lists members and
  thinker composition, and returns PCA coordinates (SVD) for the 2-D map.
- **Voices.** `GET /api/semantic/voices`: cosine matrix between thinker voices and nearest thinkers.
- **Top concepts.** `GET /api/semantic/concepts?thinker_id=&top=`: noun-like uni/bi-grams (stop words, generic words and
  proper names removed), tf-idf ranked, with occurrence and passage counts. Clicking one searches for it.
- **Ideas tab** (`GET /api/semantic/thinkers/{id}/ideas`): Defines / Criticizes / Builds on / Answers from the thinker's
  own passages by rule-based patterns (interviewers' questions and notes excluded), debates, "Where the position moved",
  tensions and top concepts.
  `POST .../relations/refine` asks the bulk AI model to confirm, relabel or drop the rule hits (capped spend, default $0.50).
- **Tensions.** Pairs of passages from different texts by the same thinker with high similarity and opposing stance cues
  (first-person revision phrases such as "no longer", "I now think", "revision"; contrast markers; negation asymmetry).
  Score = similarity x cue strength x (1 + years apart / 30). Kinds: shift, contradiction, qualification.
  `POST .../tensions/judge` asks the model (JSON `{tension, kind, explanation}`) about the top pairs; answers are stored
  and labelled AI, everything else is labelled rule-based.
- **Debates.** Tensions are grouped by topic (average-link on the pair vectors); each debate shows its positions by year
  and, when it contains a shift, the earlier -> later pair.
- **What our own research changes.** If `canon.features.hypotheses` exists (a `Hypothesis` model with a `statement`
  field and optional `project_id`), each debate that moved is compared with the project's hypothesis statements and the
  closest ones are listed with the position they sit nearer to. Otherwise the callout is hidden.

## Everything works without AI or Ollama

The default embedder is the built-in hash embedder. Set `CANON_EMBED_PROVIDER=ollama` for semantic vectors; vectors are
stored per model, so switching re-embeds lazily. Rules always run; AI only refines and is always labelled.

## Hooks

- `export_project` / `import_project`: AI tension judgments and relation refinements, keyed by work sha, page and
  paragraph (vectors and passages are rebuilt from the texts).
- `seed_demo`: builds the index and precomputes clusters, voices, concepts, relations, tensions and debates for the sample
  corpus (no network, no AI). The sample deliberately shows Vance 1993 -> 2010 and shifts for Reyes and Okafor.
- `static_paths`: status, presets, clusters (both levels, default k), voices, concepts, each thinker's Ideas, the preset and
  top-concept searches, and "more like this" for the top results of the presets. Free-text search shows
  "available when you install Canon" in the read-only demo.

## Tables

`passages` (shared corpus) and `semantic_cache` (per project, analyses kept until the index changes).
