# Schools of thought

DESIGN.md §3.7. A school is a named group of cited people. Schools form a tree (strictly, a DAG: a school can sit
under several parents), and you can analyse what your held texts cite from them, compare schools, and grow the
trees with rule-based or AI help. Every AI change waits in the review queue.

Code: `backend/canon/features/schools/` (models, `core.py` tree rules, `analysis.py`, `suggest.py`, `routes.py`) and
`frontend/src/features/schools/`. Page: Analysis > Schools (`#/schools`, `#/schools/<id>/<tab>`). Thinker page tab:
Schools.

## Data

| table | holds |
|---|---|
| `schools` | project, name (unique per project), description, colour, `created_by` human or ai, source note |
| `school_edges` | parent to child; refused when it would make a cycle |
| `school_members` | school, person (any `Person`, so anyone cited, not only thinkers you hold), circle founder / member / associate, `added_by`, source label, note, date |
| `school_events` | history of every change (school created, renamed, member added or removed, edge added or removed), with who and when |
| `school_lists` | saved lists of citing papers or authors |

The cone of a school is the school plus all its descendants; their members are counted once each.

Helpers for other features:

```python
from canon.features.schools import cone_person_ids, school_list
cone_person_ids(db, project_id, school_id, cone=True) -> list[int]
school_list(db, project_id) -> list[dict]   # id, name, parent_ids, child_ids, member_count, cone_count, colour, ...
```

## Analysis

All counts use the project's held texts and their citation events. Rejected events and self-citations (a thinker
citing themselves) are left out. Works by held thinkers are the "papers".

- **Citing papers**: held texts that cite a school's people, with members cited, works cited and events.
- **Citing authors**: held thinkers ranked by events citing the school, and their share of all their citations.
- **Citations by year**: by the year of the citing text.
- **Compare schools**: texts citing every chosen school. Balance % is the fewest events to one school divided by the
  most, within one text (100% means even). Rows are sorted by Balance; each expands to side-by-side cards listing
  which members, and which of their works, the text cites.
- **Cross-entity**: members who are held thinkers: whom do their own texts cite, and (with a second school) which
  persons both schools' texts cite.
- **Compare with all schools** (thinker page): events, members cited and share of the thinker's citations per school.

## Suggestions (all through the review queue)

Queue kinds, each with undo: `schools.add_member`, `schools.remove_member`, `schools.add_school`, `schools.add_edge`.
Proposals carry the source (`heuristic` or `provider:model`), a why text, and a group such as
"Suggest members: Substantivists". A cycle makes a proposal fail with a message rather than break a batch.

| action | rule-based (always works) | with AI (`ai.run`, judgment model, JSON) |
|---|---|---|
| Suggest members / Grow from thinkers | people co-cited with the members: score = 0.7 cosine of citing texts + 0.3 share of shared pages; evidence lists the co-citing texts | picks and labels circles from those candidates; may name up to 5 outside figures, created as persons on approval |
| Discover school of thought | people most cited on pages that mention the phrase | names the school, describes it, lists members |
| Derive from entity | a school around one person and their co-cited people | same, with a name and description |
| Extend the tree | splits members into co-citation strands (average-linkage on Jaccard) as sub-schools; suggests links to schools that overlap by 80% | refines names and may propose a parent |

`GET /api/schools/<id>/suggest-members` previews the rule-based candidates without queueing anything.

## API (all under `/api/schools`, project-scoped)

`GET ""` index with counts; `GET /status` (Autopilot line); `POST ""`; `GET/PATCH/DELETE /<id>`;
`POST|DELETE /<id>/parents`, `/<id>/children`; `GET /<id>/members?cone=`; `POST|PATCH|DELETE /<id>/members`;
`GET /people?q=` (person search); `GET /<id>/citations?cone=`, `/cross?other=`, `/growth?cone=`, `/suggest-members`;
`GET /compare?ids=1,2&cone=`; `GET /thinker/<id>?cone=`; `GET|POST|DELETE /<id>/lists`; `POST /suggest`
(`action`: members, grow, derive, discover, extend; `use_ai`).

## Demo and export

`seed_demo` builds six schools over the sample corpus (Historical sociology above Substantivist economic sociology and
Fiscal-military state theory; the latter also under New institutional economics; Political Marxism and World-systems
standing alone), with backdated history and a few pending rule-based proposals. `static_paths` lists the index, each
school's tabs (cone on and off), every school pair, every cross-entity pair and each thinker's comparison.
Export and import use person keys and school names, never database ids.
