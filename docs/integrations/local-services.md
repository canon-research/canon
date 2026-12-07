# Local services: GROBID, Ollama, OpenAI-compatible servers

All three are optional, run on your own machine, and keep working with `CANON_OFFLINE=1`
("offline" means no internet; services marked `local` are not blocked). Without them Canon uses its rule-based
extractor and has no LLM pass. Each setting can be an environment variable or saved on the Integrations page.

## GROBID: better citation extraction from PDFs

[GROBID](https://github.com/kermitt2/grobid) parses scholarly PDFs into structured references, footnotes and
in-text citation pointers. Canon sends each PDF it ingests to GROBID and turns the result into citation events
marked method `grobid`. If GROBID is off, unreachable, errors, or finds nothing, Canon silently uses the rules.

```bash
docker compose --profile grobid up -d grobid     # grobid/grobid:0.9.1-crf on port 8070
export GROBID_URL=http://localhost:8070
```

The compose service uses the light `-crf` image (about 500 MB). For the deep-learning models use
`grobid/grobid:0.9.1-full` (about 8 GB, about 4 GB RAM, GPU optional).
Check it from Integrations (calls `/api/isalive`).

| Variable | Meaning |
|---|---|
| `GROBID_URL` | Server URL. Unset means GROBID is off and no request is ever made. |

Details: the TEI result is cached in the database under the PDF's SHA-256. Re-extracting a work later therefore
needs neither the PDF nor the server: the cached TEI is reused. Without a cached TEI, re-extraction uses the
rules. Human decisions (confirmed or rejected events) are kept across re-extraction as before.
Citations are not consolidated against Crossref (`consolidateCitations=0`), so GROBID itself makes no outside calls.

## Ollama: a local LLM for the optional verification pass

```bash
# install from https://ollama.com, then
ollama pull llama3.1:8b
export OLLAMA_MODEL=llama3.1:8b       # setting OLLAMA_URL or OLLAMA_MODEL turns Ollama on
```

| Variable | Default |
|---|---|
| `OLLAMA_URL` | `http://localhost:11434` |
| `OLLAMA_MODEL` | `llama3.1:8b` |
| `OLLAMA_MODEL_BULK` | the same as `OLLAMA_MODEL` (use a smaller model for speed) |
| `CANON_LLM_PROVIDER` | `anthropic`, `ollama`, `openai_compat` or `none` |

Selection: if `CANON_LLM_PROVIDER` is set, it wins. Unset, Canon keeps its old behaviour (Anthropic when its key
is set); otherwise it uses Ollama only when `OLLAMA_URL` or `OLLAMA_MODEL` is set, and else has no LLM.
Changing settings takes effect within a few seconds, with no restart. Local runs cost 0 in the AI runs log.
Small models are weaker at the strict JSON the verification pass asks for; unparseable answers are skipped.

## OpenAI-compatible servers (LM Studio, llama.cpp, vLLM, LocalAI)

```bash
export CANON_LLM_PROVIDER=openai_compat
export OPENAI_COMPAT_URL=http://localhost:1234/v1      # LM Studio's default
export OPENAI_COMPAT_MODEL=<model name as the server lists it>
export OPENAI_COMPAT_API_KEY=...                       # only if the server wants one
```

Canon calls `POST {OPENAI_COMPAT_URL}/chat/completions`; the Integrations "test" button lists `/models`.

## Verification status

API shapes were checked against the GROBID and Ollama documentation (image tag `0.9.1`, port 8070,
`/api/chat` with `stream: false`, `prompt_eval_count`/`eval_count`). Not tested against live servers: all tests use
mocked HTTP. The default Ollama model `llama3.1:8b` is a popular, widely available choice, not a benchmarked one.
