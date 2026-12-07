# Re-read a claim

Page: **Re-read a claim** (`#/claims`, Writing). Paste a passage where someone else quotes or interprets an author, plus its footnote, or upload a screenshot.

1. The footnote is parsed (author, title, year, page) with the extractor's helpers.
2. The cited work is found among the project's held texts (author, title, year), then the printed page in the held copy. If the quotation is not on that page the whole text is searched, and the result says so.
3. The quotation is compared after normalising quotes, dashes and whitespace: exact, near (with similarity and a word-level diff) or missing. Ellipses split a quotation into fragments.
4. The claim is weighed (`accurate | partly | misleading | unsupported`, plus `unchecked` when the work is not held): an AI judgment from the source page, or a rule-based verdict from the quote match and wording overlap. The quotation check itself is always rule-based.

Endpoints: `POST /api/claims/check`, `POST /api/claims/transcribe` (multipart `image`, PNG/JPEG), `GET /api/claims/capabilities`, `GET /api/claims`, `GET/DELETE /api/claims/{id}`. Checks are stored in `claim_checks`.

Screenshots need an image-capable provider: Claude, or Ollama with a vision model named in `CANON_VISION_MODEL`. Otherwise the endpoint returns 400 "paste the text instead". The transcription fills the two boxes so you can correct it before checking.
