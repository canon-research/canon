# Cohorts

A cohort is a school, a tradition or a debate named by a phrase ("the fiscal-military state"), tested against one thinker. Page: **Cohorts** (`#/cohorts`, Analysis).

## Pipeline

Each step is its own endpoint, `POST /api/cohorts/{id}/steps/{plan|members|check|dossiers|memo|all}`; `all` runs whatever is still missing and stops at the cap.

1. **Plan** (judgment model). Fallback: a templated plan from the thinker's corpus data.
2. **Name members** (judgment model, JSON `[{name, circle, why}]`). Fallback: members of the best-matching school if the schools feature is present (`cone_person_ids`, `school_list`), otherwise the people the thinker cites most on pages that share the phrase's words. Members are added through the review queue (`cohorts.add_member`, applied at once and undoable). Add or remove members by hand any time.
3. **Check**: every member is matched to a person in the ledger (match notes such as "matched by initial", "matched by surname only") and marked engaged or never cited, with events, texts, years, works held/cited and lenses (accuracy, reception, criticism).
4. **Dossiers** (cheap model), one per engaged, kept member; "again" re-checks and rewrites one. Fallback: an extractive dossier of counts and passages.
5. **Synthesis memo** with a thesis headline (judgment model). Fallback: a structured comparative summary.

Strike/keep removes a member from steps 4 and 5. Each step shows its model and cost. Before a step runs, its estimate is compared with the cap (`ai.Budget` seeded with the cohort's spend); a step that would pass it is refused with "≈ $X (cap $Y)". Status line: "N of M members engaged · K never cited · spent $X · estimate ≈ $Y (cap $Z)".

Other endpoints: `GET/POST /api/cohorts`, `GET/PATCH/DELETE /api/cohorts/{id}`, `POST /members`, `PATCH/DELETE /members/{mid}`, `POST /members/{mid}/again`, `GET /people`. Tables: `cohorts`, `cohort_members`. Export/import use person keys; the demo seeds one fully rule-based cohort on Reyes.
