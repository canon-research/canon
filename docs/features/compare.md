# Compare thinkers

Open **Compare thinkers** (Analysis) and pick two or more thinkers ("Add a thinker...").

## Two thinkers
A split-circle chart of the people both cite. Horizontal position is who cites the person more (10x, 3x, equal, 3x, 10x), area is the smaller of the two counts, and each circle is split in two halves coloured by each thinker's deepest engagement (from the Engagement tab). Labels read "A's count | B's". The two thinkers sit at the edges with how often each cites the other. Switch between Detail and Overview.

Below: the people only one thinker cites (deepest engagement first), the Jaccard overlap for people and works, a note on self-citations (they are left out and counted), the shared people table (events and texts per thinker, Min, Sum, held) and the shared works table.

## Three or more
A Jaccard heatmap for every pair and bars for every combination of thinkers (who cites exactly what together).

## How do they use the same person?
Click a shared person. You get each thinker's contexts side by side, a usage-similarity score (cosine similarity between the averages of their context vectors) and the most and least similar pairs. With the built-in embedding model similarity reflects wording; connect an embedding model for meaning. Nothing here uses a language model, and nothing is stored apart from embeddings.

The universe filters (minimum events, years, text types, where cited) apply.
