# Reading bundles

Page: **Reading bundles** (`#/bundles`, Writing): a rail of bundles with status and counts, and a detail view.

**Origins.** From a footnote (`POST /api/bundles/from-footnote`): the citing text; what the note cites (every event sharing that note); held texts by other thinkers that cite the same works; texts whose snippets criticise those people; held texts from before and after the cited year. Also from a search, from a cohort, or by hand (search held works, or add a free citation).

**Assemble** groups items into a numbered outline: AI JSON, with fixed sections as fallback ("1 The citing text · 2 What the footnote cites · 3 Who else cites it · 4 Critiques · 5 Before and after <year>").

**Tracking.** Acquisition per item (wanted, arrived, being fetched, not found; held texts are arrived), must-read, read. Counts: "Wanted · N (M must) · K arrived · J being fetched · L not found" and "Readings · R of T read".

**Stale and rebuild.** A fingerprint of the works, cited works and event counts involved is stored on assembly. If the corpus changes, the bundle shows stale; Rebuild repopulates it, keeping your marks, notes and hand-added items.

**Export** (`GET /api/bundles/{id}/export?format=markdown|bibtex|zip`): reading list, BibTeX, or a ZIP with one .txt per held work. "Copy path" copies the ZIP URL.

Tables: `bundles`, `bundle_items`.
