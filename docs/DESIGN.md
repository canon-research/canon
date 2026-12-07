**Canon Research**  
Design Document  
Version 0.2 | December 2026

### 1. Vision
Canon Research is a research environment for scholars doing deep, multi-text, multi-author intellectual work. It provides full functional parity with the capabilities demonstrated in Evgeny Morozov’s Stacks (citation extraction and verification, engagement classification, shared citation universes, secondary-literature triage, schools of thought, radial visualizations, ledgers, and support for hypothesis testing) while adding stronger AI assistance, collaboration, semantic search, explicit hypothesis tracking, open architecture, and better export and integration paths.

The system is designed so a researcher or small team can operate at larger scale and greater precision while remaining firmly in control of interpretation.

### 2. Goals
- Full functional parity with Stacks as portrayed in Morozov’s posts and screenshots.
- Faster, more reliable citation extraction and verification.
- Richer analysis of how authors use sources, not only that they cite them.
- Native support for tracking and testing explicit research hypotheses.
- Collaboration without forcing users into a single cloud.
- Excellent export paths into writing tools.
- Local-first or self-hosted options so the corpus stays under the user’s control.

### 3. Core Feature Set

**3.1 Corpus & Author Management**  
- Author bundles with full texts (PDFs, EPUBs, HTML, plain text, interviews, blog posts).  
- Multi-language support with optional on-the-fly translation of passages for comparison.  
- Coverage tracking (works held vs. known, verification status).  
- Variants, translations, and editions linked.  
- Projects, views, starred items, and saved searches.  
- Folder-level and project-level sharing with private/shared/public scopes.

**3.2 Citation Extraction & Ledgers**  
- Extraction of in-text, footnote, endnote, and reference-list citations.  
- Resolution to works and persons.  
- Event counts, location, and context snippets.  
- AI-assisted verification that extraction is complete and accurate.  
- Reverse citations (“cited back”).  
- Confidence scores on every extraction.  
- Human correction loop that improves future results.  
- Bulk re-verification.

**3.3 Engagement Classification**  
- Depth labels: Central, Substantive, Supporting, Passing, Not assessed.  
- AI-generated justifications and short summaries.  
- Source-engagement overviews.  
- User-defined engagement schemas.  
- Multi-label tagging (e.g., “builds-on,” “criticizes,” “misreads”).  
- Evidence-linked judgments that can be audited.

**3.4 Citation Universe Visualizations**  
- Radial/bubble graphs centered on an author.  
- Size by citation volume or engagement; color by deepest engagement; position by first-cited year or density.  
- Rich filters (years, text types, where cited, how cited, minimum events, top-N, strict author matching).  
- Force-directed network view.  
- Timeline-linked brushing.  
- Comparison overlays.  
- Export to SVG, PNG, and interactive HTML.

**3.5 Shared Citation Universes**  
- Side-by-side or split-circle views for two or more thinkers.  
- Shared / only-A / only-B lists.  
- Jaccard and other overlap metrics.  
- Tables of events and texts per thinker.  
- N-way comparisons.  
- Difference highlighting of usage via aligned context snippets or embeddings.

**3.6 Secondary Literature / Research Triage**  
- Rank external papers by how many works of a selected set of authors (or entire school) they cite.  
- Distribution matrices, balance/relevance scores, and coverage views.  
- “Cite all of them” mode.  
- Semantic re-ranking against a user research question.  
- Automatic monitoring for new papers.  
- One-click harvest into the personal corpus.

**3.7 Schools of Thought & Cross-Entity Analysis**  
- Hierarchical schools.  
- Cross-school intersection discovery.  
- Shared-citation analysis across thinkers, schools, journals, and topics.  
- User-editable school trees with provenance.  
- Automated suggestion of candidate members.  
- Growth and change tracking over time.

**3.8 Hypothesis & Claim Tracking**  
- Explicit hypothesis objects linked to evidence (citations, passages, memos).  
- Support / Weaken / Contradict / Irrelevant tagging.  
- Quick “test this claim against the corpus” action that surfaces relevant passages and AI-summarized fit.  
- Revision history of hypotheses.

**3.9 Semantic & Conceptual Layer**  
- Embeddings of passages, works, and author “voices.”  
- Conceptual search (“texts that treat market dependence the way Brenner does after 1990”).  
- Similarity clusters beyond pure citation.  
- AI-assisted contradiction or tension detection across an author’s corpus.

**3.10 Memos, Analyses, and Writing Support**  
- Memos attached to citations, persons, works, or hypotheses.  
- Author analyses and essay drafts.  
- Structured outline generation from selected evidence.  
- Export to Markdown, LaTeX, or Zotero.  
- Citation-style formatting.

**3.11 Collaboration & Access**  
- Multi-user projects with roles (owner, editor, viewer).  
- Commenting and suggestion mode on memos and hypotheses.  
- Optional public or semi-public sharing of visualizations and triage results.  
- Local-first mode with optional sync.

### 4. High-Level Architecture
- **Frontend**: Web application (React or equivalent) with progressive enhancement for local use.  
- **Backend**: API service (Python/FastAPI or Node) + relational database (PostgreSQL) for structured data + vector store for embeddings + full-text search (Postgres or Elasticsearch).  
- **AI Service Layer**: Abstraction over multiple LLM providers; versioned prompt templates; result caching; cost tracking.  
- **Ingestion Pipeline**: PDF/text parsing, citation extraction, metadata enrichment, embedding generation.  
- **External Data Connectors**: Semantic Scholar, OpenAlex, Crossref, arXiv, optional user-supplied Zotero library.  
- **Storage Options**: Cloud, self-hosted, or fully local (with reduced external triage).

### 5. Data Model (simplified)
- Thinker, Work, TextChunk, CitationEvent, EngagementJudgment  
- School, SchoolMembership  
- Hypothesis, EvidenceLink  
- Memo, Annotation  
- Project, User, Permission  
- ExternalPaper (for triage results)  
- Embedding vectors linked to chunks and works

### 6. AI Responsibilities
- Citation extraction verification and repair suggestions.  
- Engagement classification with auditable reasoning.  
- Passage summarization and “why this rank” explanations.  
- Relevance ranking for triage against a research question.  
- Semantic similarity and tension detection.  
- Optional first-draft memo or outline generation (always clearly marked as AI-assisted).  
- Users can always override, correct, or disable any AI step.

### 7. UI Principles
- Dark, high-information-density interface.  
- Persistent context panels (ledger, hypothesis, memo) that can be docked.  
- Strong filter state that can be saved and shared.  
- Keyboard-driven power-user flows alongside mouse/touch.  
- Explicit “AI generated” and confidence indicators everywhere.

### 8. Differentiation from Stacks
- Explicit hypothesis objects with evidence linking.  
- Semantic and conceptual search plus tension detection beyond citation counts.  
- Collaboration and sharing without requiring a central service.  
- Stronger auditability and human correction loops on AI outputs.  
- Better export and writing-tool integration.  
- Open or self-hostable architecture.  
- N-way comparisons, monitoring, and richer visualizations.  
- User-definable engagement schemas and school structures.

### 9. Suggested Phased Roadmap
1. **Foundation**: Corpus ingest, full-text search, basic citation extraction, ledgers, simple radial visualization.  
2. **Parity**: Engagement classification, shared universes, secondary triage, schools of thought.  
3. **Enhancement**: Hypothesis tracking, semantic layer, improved AI loops, export.  
4. **Collaboration & Polish**: Multi-user support, monitoring, advanced visualizations, local-first mode.

### 10. Open Decisions
- Default AI provider(s) and local-model support.  
- Licensing model (open-source core + optional hosted service is a natural fit).  
- Exact depth of automatic relation extraction (builds-on, criticizes, etc.).

This document defines Canon Research with complete coverage of the functionality shown in Stacks plus the extensions that make the system more powerful, transparent, collaborative, and usable by others.
