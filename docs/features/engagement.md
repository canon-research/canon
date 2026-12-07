# Engagement

Engagement says how deeply a thinker engages each person (and each work) they cite. Open a thinker and use the **Engagement** tab.

## What you see
- **Source engagement card**: "N of M cited works assessed", the spread across depth levels (Central, Substantive, Supporting, Passing, Not assessed), the top Central works, and a reminder that judgments describe the prepared corpus while filters only change which citations are shown.
- **Judgments by person**: depth, how cited (builds on, criticizes, ally, comparison, evidence, subject, cites, misreads, with counts), a one-line summary and the rationale. Rows are sorted by importance (depth weight x events).
- **Universe**: colour circles by "depth of engagement", or size them by engagement importance. **People** shows the same badges, with a rationale tooltip and "How cited" tags.
- **Ledger drawer**: cited works by importance, each with a badge, rationale and "Why this rank" passages that link to the PDF page and the printed page; "N of M citation records located for assessment"; "cited back?"; and "explain this citation" per event.
- **Timeline** tab: citations per year of the citing text, and small multiples for the 12 leading persons on one shared scale.

## Rule-based or AI
Every judgment is labelled: **rule-based**, **AI** (with model and cost) or **human**.
- The rule-based classifier is always on and free. It uses event counts, the number of citing texts, where and how the person is cited, snippet length and cue phrases ("builds on", "against", "fails to", "unlike"...). It does not read the argument.
- With an AI provider connected, tick "Use AI" to send each leading person's top passages to the model. Use **Estimate cost** first and set a **spending cap**; when the cap is reached the rest are judged by rules.
- Your own decisions: choose **Override** on a person or work to set depth and relations. Human judgments are kept on every re-run, have an audit history, and can be reverted.

## Schemas
Each project has an active schema: a depth scale and a relation vocabulary. The built-in default can be copied; custom schemas can use any 2 to 8 depth levels and relation labels with cue phrases for the rule-based classifier. Judgments belong to the schema they were made with.
