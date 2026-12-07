# Canon Research

**See whom a thinker cites, where, how deeply, and what it means for your argument — across everything they wrote.**

Canon Research is a free, open-source research environment for deep reading across many texts and authors. Give it an author's books and articles and it pulls out every citation (in the text, in footnotes, in endnotes, even unnamed allusions), builds a checkable ledger for each person cited, judges how deeply each source is engaged, and draws the author's citation universe. From there you can compare thinkers, map schools of thought, rank the secondary literature, test hypotheses against the texts, and write it all up. You stay in charge: every extraction and every AI judgment can be checked, corrected or undone, and everything runs on your own computer.

**[Try the live demo »](https://canon-research.pages.dev)** (read-only, fictional sample authors) · **[Install it](#install)** (one command, no setup, your papers stay private)

![Citation universe of a sample author](docs/screenshots/2-citation-universe.png)

## Install

**Mac or Linux.** Open Terminal and paste:

```bash
curl -LsSf https://raw.githubusercontent.com/canon-research/canon/main/scripts/install.sh | sh
```

**Windows.** Open PowerShell and paste:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/canon-research/canon/main/scripts/install.ps1 | iex"
```

That's all. The installer needs no admin rights and no Python: it fetches everything it needs, puts a **Canon Research** launcher on your Desktop (Mac, Windows) or in your apps menu (Linux), and opens Canon in your browser. On the welcome page, click **Load the sample** to explore, or drop in an author's PDFs and see their citation universe a minute later. Your library lives in a `Canon Research` folder in your home folder; nothing is uploaded anywhere. Details and troubleshooting: [docs/INSTALL.md](docs/INSTALL.md).

With Docker instead: `git clone https://github.com/canon-research/canon && cd canon && docker compose up`, then open http://localhost:8000.

**AI is optional.** Every feature works without it, using Canon's built-in rules. For AI judgments, connect Claude (an Anthropic API key; each run shows its cost and can be capped) or a free local model through [Ollama](https://ollama.com), which Canon picks up automatically when it is running.

## What it does

| | |
|---|---|
| **Projects** | Each project gathers the thinkers you study together, with its own schools, hypotheses, memos, saved views and review queue. Create, rename, switch, star, archive, duplicate, export and import. |
| **Citation ledgers** | Every citation event, where and how it was made, the sentence and the note, page links to the PDF page and the printed page, a confidence score. Confirm, reject or correct; your decisions survive re-extraction. |
| **Citation universes** | Radial chart of whom an author cites: size by events, distance by number of citing texts, angle by first citation, colour by depth of engagement. Filters for years, text types, where and how cited, self-citations. |
| **Engagement** | Depth labels (Central, Substantive, Supporting, Passing) and relations (builds on, criticizes, misreads…) for every cited person and work, with a rationale and the passages behind it. Define your own scale and vocabulary. "Explain this citation" on any event. |
| **Compare thinkers** | Shared citation universes for two to six thinkers: split-circle chart, Jaccard overlap, shared and only-A/only-B lists, shared works, and how each uses the same source, side by side. |
| **Secondary literature** | Rank papers by how many works of chosen thinkers, schools or collections they cite; balance, breadth and coverage matrix; "cite all of them" mode; re-rank against your research question; one-click harvest; citation watches for new papers. Held versus known works, with harvest jobs and coverage per thinker. |
| **Schools of thought** | Schools as a graph (a school can sit under several parents), members with circles and provenance, intersections between schools, a thinker's affinity to every school, growth over time, and AI or rule-based suggestions for members and sub-schools. |
| **Cohorts** | Test a thinker against a whole tradition named by a phrase: plan, members, a check against the ledger, a dossier per engaged member and a synthesis, with a cost estimate and a spending cap. Strike or keep members, re-run any step. |
| **Concepts & semantic search** | Search by meaning ("texts that treat credit the way Vance does"), similarity clusters, author voices, top concepts, what an author defines, criticizes and builds on, and tensions where their position moved over time. |
| **Hypotheses** | Explicit claims with evidence tagged support, weaken, contradict or irrelevant; "test this claim against the corpus"; a full revision history. |
| **Re-read a claim** | Paste a passage where someone quotes or interprets an author (or a screenshot of it): Canon finds the cited page in your copy, checks the quotation word by word and weighs the reading. |
| **Memos & writing** | Memos attached to anything, with versions; outlines from evidence, author essays, pair memos, "ask about this author". Export to Markdown, LaTeX + BibTeX or Zotero, in Chicago, APA or MLA style. |
| **Reading bundles** | Build a reading list from a single footnote: what it cites, who else cites it, the critiques, grouped into an outline, with acquisition and reading progress. |
| **Review queue** | AI never changes your data on its own. Every proposed change waits for your click, or applies under Autopilot and can be undone. |
| **Collaboration** | Optional multi-user mode with owner, editor and viewer roles; comments and suggested edits on memos and hypotheses; share links and self-contained HTML exports of any view; sync a project with another Canon install or through a shared folder. |

| Engagement | Shared universe |
|---|---|
| ![Engagement](docs/screenshots/5-engagement.png) | ![Compare](docs/screenshots/6-compare.png) |
| **Schools of thought** | **Secondary literature** |
| ![Schools](docs/screenshots/7-schools.png) | ![Secondary literature](docs/screenshots/8-secondary-literature.png) |
| **Cohort** | **Hypothesis** |
| ![Cohort](docs/screenshots/9-cohort.png) | ![Hypothesis](docs/screenshots/11-hypothesis.png) |

Inspired by the citation-mapping ideas shown in Evgeny Morozov's Stacks, with auditable AI assistance, free scholarly integrations and a local-first design. The design is in [docs/DESIGN.md](docs/DESIGN.md); each feature has a short guide in [docs/features/](docs/features/).

## Run from source

You need Python 3.10+ and Node 18+.

```bash
git clone https://github.com/canon-research/canon
cd canon

# frontend (built once; the backend serves it)
cd frontend && npm install && npm run build && cd ..

# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,llm]"
canon            # or: uvicorn canon.api:app --port 8000
```

For frontend development with hot reload, keep the backend running and run `npm run dev` in `frontend/` (it proxies `/api` to port 8000). Run the tests with `cd backend && pytest -q`.

### Your own corpus

Put each author's texts in their own folder, then use **Ingest folder** in the Library with the parent folder's path:

```
my-corpus/
  brenner-robert/
    bundle.json        # optional
    1976-agrarian-class-structure.pdf
    1977 The Origins of Capitalist Development.txt
```

`bundle.json` gives the author's name and each file's title, year and kind (`article`, `chapter`, `book`, `thesis`, `magazine`, `interview`, `podcast`, `other`); see [sample_corpus/thornfield-ada/bundle.json](sample_corpus/thornfield-ada/bundle.json). Without it, the folder name becomes the author (`brenner-robert` becomes "Brenner, Robert") and a leading year in the file name becomes the year. You can also upload files from the Library page.

Plain-text files give the best results. Mark pages with a line like `[[page 41]]` (the printed page number), footnotes as `[^3]` in the text with `[^3]: …` definitions, endnotes under a `Notes` heading, and the bibliography under `References`. PDFs work too: pages come from the PDF, printed page numbers are read from the page header or footer, and numbered note lines at the bottom of a page are read as footnotes, with lower confidence.

### Settings

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./canon.db` | Use `postgresql+psycopg://…` for Postgres (written for, not yet tested) (`pip install -e ".[postgres]"`; `docker compose --profile postgres up -d db` starts one) |
| `ANTHROPIC_API_KEY` | unset | Turns on the optional LLM check (`pip install -e ".[llm]"`). `ant auth login` also works |
| `CANON_LLM_MODEL_BULK` | `claude-haiku-5-5` | Model for the bulk extraction check |
| `CANON_LLM_MODEL` | `claude-opus-5-5` | Model for judgment work: engagement rationales, essays, memos, cohorts |
| `CANON_LLM_PROVIDER` | auto | `anthropic`, `ollama`, `openai_compat`, or `none` to switch AI off entirely |
| `CANON_OFFLINE` | unset | `1` stops every network call; cached lookups and local services still work |
| `CANON_DEMO` | unset | `1` makes the app a public read-only demo: every write route returns 403, no AI and no outside requests, per-IP rate limit (`CANON_DEMO_RATE_LIMIT`, default 60/min). Serves a prebuilt database (see below) |
| `CANON_CONTACT_EMAIL` | unset | Your email for the OpenAlex, Crossref and Unpaywall polite pools (needed by Unpaywall) |
| `CANON_EMBED_PROVIDER` | `hash` | Embeddings for semantic search: `hash` (built in), `ollama` (`OLLAMA_EMBED_MODEL`, default `nomic-embed-text`) or `openai_compat` |
| `CANON_AUTH` | unset | `1` turns on multi-user mode (sign-in tokens, roles). Off by default: a local install has no login |
| `CANON_WATCHES` | on | `0` stops the hourly background check of citation watches |
| `CANON_HOME` | `~/Canon Research` | Where the `canon` launcher keeps your library |

### Public demo

`scripts/build-static-demo.sh` builds the read-only demo as plain files: it ingests the fictional sample corpus, fills every feature with example content made by the rule-based paths (no AI, no network), saves every page's data as JSON, and builds the app in static mode. Deploy `frontend/dist` to any static host (the official demo runs on Cloudflare Pages). `CANON_DEMO=1` runs the same read-only demo from the Python server instead.

The sample corpus is fictional: four invented scholars citing real works. See [sample_corpus/README.md](sample_corpus/README.md).

## Integrations (all free, all optional)

Canon runs fully offline. Switch on any of these from the **Integrations** page or with environment variables, and the **Discover** page, the ledger's *Match* and *Find open-access copy* actions, and one-click **Add to corpus** start using them. Responses are cached, every service is rate-limited to its published limits, and `CANON_OFFLINE=1` stops all network calls. Full details: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

| Service | What it adds | Setup |
|---|---|---|
| [OpenAlex](https://openalex.org) | Search 250M+ works, citations, references, authors, OA links | Nothing. Optional free `OPENALEX_API_KEY` |
| [Semantic Scholar](https://www.semanticscholar.org/product/api) | Citing sentences, citation intents, "influential" flags | Nothing. Optional free `SEMANTIC_SCHOLAR_API_KEY` for a dedicated rate |
| [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | Verifies DOIs; deposited reference lists | Nothing. `CANON_CONTACT_EMAIL` joins the polite pool |
| [OpenCitations](https://opencitations.net) | Open citation links by DOI | Nothing. Optional `OPENCITATIONS_ACCESS_TOKEN` |
| [DataCite](https://datacite.org) | DOIs for datasets, theses, preprints, Zenodo | Nothing |
| [ORCID](https://orcid.org) | Identify cited people and their works | Nothing |
| [Unpaywall](https://unpaywall.org) | Legal free copies of a DOI | `CANON_CONTACT_EMAIL` |
| [CORE](https://core.ac.uk/services/api) | Open-access repository full texts | Free `CORE_API_KEY` |
| [arXiv](https://arxiv.org) | Preprints and their PDFs | Nothing |
| [Europe PMC](https://europepmc.org) | Life-science literature, OA full text, citations | Nothing |
| [Open Library](https://openlibrary.org) | Books, editions, public scans | Nothing |
| [Internet Archive](https://archive.org) | Out-of-copyright books and periodicals (PDF or OCR text) | Nothing |
| [DOAJ](https://doaj.org) | Open-access journal articles | Nothing |
| [GROBID](https://github.com/kermitt2/grobid) | Better reference and footnote extraction from PDFs | `docker compose --profile grobid up -d grobid`, then `GROBID_URL=http://localhost:8070` |
| [Ollama](https://ollama.com) | Local LLM for the extraction check, no data leaves your machine | Install Ollama and `ollama pull llama3.1:8b`; Canon detects it (set `CANON_OLLAMA_AUTODETECT=0` to stop that) |
| LM Studio, llama.cpp, vLLM, LocalAI | Any OpenAI-compatible local model server | `CANON_LLM_PROVIDER=openai_compat`, `OPENAI_COMPAT_URL`, `OPENAI_COMPAT_MODEL` |
| [Zotero](https://www.zotero.org/support/dev/web_api/v3/start) | Import PDFs from a collection; export cited works to a collection | `ZOTERO_API_KEY`, `ZOTERO_LIBRARY_ID` (or `ZOTERO_LOCAL=1` for Zotero 7's local API). Without a key, use the CSL-JSON/RIS export and Zotero's *File → Import* |
| BibTeX, RIS, CSL-JSON, CSV | Bibliographies of held or cited works, ledger spreadsheets | Nothing (works offline) |
| MCP server | Lets Claude and other AI clients read your corpus, ledgers and search | `pip install -e ".[mcp]"`, then `claude mcp add canon -- python -m canon.mcp_server` |

Setup guides: [scholarly metadata](docs/integrations/scholarly.md), [open access](docs/integrations/open-access.md), [local services](docs/integrations/local-services.md), [Zotero, exports and MCP](docs/integrations/zotero-and-mcp.md).

## Layout

How the pieces fit, and how to add a feature: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

- `backend/canon/features/`: one package per feature (projects, queue, engagement, compare, triage, schools, hypotheses, memos, semantic, cohorts, claims, bundles, collab)
- `backend/canon/integrations/`: outside services (`http.py` cached client, `sources/` one module per service); `backend/canon/routes/`: their API routes
- `backend/canon/`: FastAPI app (`api.py`), data model (`models.py`), extractor (`extract.py`), ingest and name resolution (`store.py`), search (`search.py`), LLM layer (`llm.py`, `verify.py`)
- `frontend/src/`: React + d3 UI; `features/registry.tsx` lists every page, `features/<name>/` holds each feature's screens
- `docs/API.md`: the HTTP API
