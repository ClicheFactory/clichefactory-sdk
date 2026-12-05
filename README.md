# ClicheFactory (Python SDK)

## Introduction

ClicheFactory is a structured data extraction SDK. It parses documents (PDF, images, Office, email, etc.) and extracts structured data into Pydantic models — locally with your own LLM keys, or via the ClicheFactory service. Training is managed through [ClicheFactory](https://clichefactory.com) (BYOK only — supply your OpenAI, Gemini, or Anthropic key); the SDK consumes trained artifacts via `artifact_id`.

## Installing

```bash
pip install clichefactory
```

For local parsing/OCR (Docling/PyMuPDF/Tesseract/etc.):

```bash
pip install "clichefactory[local]"
```

## Quickstart

### Local extraction from text

```python
from pydantic import BaseModel
from clichefactory import Endpoint, factory

class Invoice(BaseModel):
    invoice_number: str | None = None
    total_amount: float | None = None

client = factory(
    mode="local",
    model=Endpoint(provider_model="gemini/gemini-3-flash-preview", api_key="..."),
)

c = client.cliche(Invoice)
invoice = c.extract(text="Invoice #123 total 99.00 EUR")
print(invoice)
```

Local mode does **not** pick a default model: you must pass `model=Endpoint(...)` (or `llm=` for compatibility) **or** set `LLM_MODEL_NAME` and `LLM_API_KEY` in the environment. If parsing options use OCR LLM fallback or VLM refinement, configure an OCR LLM the same way (`ocr_model` / `OCR_MODEL_*` env vars) or disable those fallbacks (see [`ParsingOptions`](#parsingoptions)).

### Local extraction from file

Requires `clichefactory[local]`. Parses the document (OCR if needed), converts to markdown, then extracts structured data via the LLM.

```python
invoice = c.extract(file="/path/to/invoice.pdf")
```

### Fast extraction (file bytes direct to LLM)

Skips OCR/parsing entirely — sends the raw file to a multimodal LLM.

```python
invoice = c.extract(file="invoice.pdf", mode="fast")
```

For PDFs and the common image MIMEs (`image/jpeg|png|gif|webp`) this is a single multimodal LLM call. For formats that vendors do not accept as raw bytes (email `.eml`, Office docs `.docx`/`.xlsx`/`.odt`/`.doc`, `.csv`, `.txt`), `mode="fast"` transparently parses the file to markdown locally and runs a single text-mode extraction call — still one LLM hit, just preceded by a local parse step. No code changes required from you. Each `AIClient` declares its supported MIMEs via `supports_bytes(mime)`; `OllamaAIClient` always degrades because Ollama doesn't accept multimodal inputs in the SDK's MVP.

### Service mode (SaaS)

```python
from clichefactory import factory

client = factory(api_key="cliche-...")  # mode defaults to "service"

c = client.cliche(Invoice)
invoice = c.extract(file="/path/to/invoice.pdf")
```

**Service URL:** The SDK talks to the public ClicheFactory API (`https://api.clichefactory.com`) out of the box — no configuration needed. To point at a different ClicheFactory backend (local development, self-hosted instance), set **`CLICHEFACTORY_API_URL`** (e.g. `http://localhost:4000`) or pass **`base_url=`** to `factory()`. An explicit `base_url=` argument always wins over the env var.

Local paths (and raw bytes) are automatically uploaded by the SDK before the service processes them.

#### Retries and idempotency

Service-mode requests retry automatically on transient transport errors and on the standard transient HTTP statuses (`408`, `425`, `429`, `500`, `502`, `503`, `504`). Backoff is bounded (max 4 attempts, max 8 s per sleep) and `Retry-After` is honored when the server sends it (capped at 30 s). Non-retryable `4xx` responses (e.g. invalid API key, validation errors) still fail fast — the SDK does not retry those.

Each retried request reuses the same idempotency key, so the service replays its cached response instead of re-running the work or re-billing for it. This is invisible to your code; you don't need to do anything to opt in.

### Trained extraction

Training currently runs in BYOK mode only. Train through [ClicheFactory](https://clichefactory.com) using your own LLM key (OpenAI, Gemini, or Anthropic). Once you have a trained artifact, use it via `artifact_id`:

```python
from clichefactory import factory

client = factory(api_key="cliche-...")
cliche = client.cliche(Invoice, artifact_id="art_8cee...")
result = cliche.extract(file="document.pdf")
```

**API keys:** Use a key from **ClicheFactory → Settings → API Keys** (`cliche-...`). Those keys authenticate as your account and are billed against your credits. They are not the same as internal operator keys used between ClicheFactory services.

**BYOK vs hosted (service mode):**

- **BYOK** — Pass `model=Endpoint(..., api_key=...)` (and optionally `ocr_model=`) so extraction/OCR use your LLM credentials. Billing uses the BYOK rate. Training requires this path.
- **Hosted (extraction only)** — Omit `model` / `ocr_model` so the platform runs the LLMs. Your Pydantic schema must still match the trained pipeline's output shape (as exported from ClicheFactory). Hosted training is on the roadmap.

**Explicit `mode` vs artifact default:** You can pass `mode=` (e.g. `mode="trained"`) or omit it. When the artifact defines a pipeline mode (e.g. `robust-trained`), the service can apply that mode automatically if you do not override it.

**`robust-trained`:** Requires an artifact trained with the verification pipeline (`VerifiedExtractor`). If you only trained a single-step extractor, use default extraction or `mode="trained"` instead of forcing `robust-trained`.

### Saved configs (`config_id`)

Save an extraction setup in [ClicheFactory](https://clichefactory.com) — schema, mode, trained artifact, and BYOK model/key — publish it for API access, and reference it by `config_id` (`cfg-...`). The platform applies the saved settings, so you don't have to repeat them in code (service mode only).

```python
from clichefactory import factory

client = factory(api_key="cliche-...")

# Typed: keep your Pydantic model, let the config supply mode / artifact / BYOK.
invoice = client.cliche(Invoice).extract(file="document.pdf", config_id="cfg-8e42...")  # -> Invoice

# Schemaless: omit the model and let the config provide the schema too.
data = client.cliche().extract(file="document.pdf", config_id="cfg-8e42...")  # -> dict
```

You can also bind a config to a cliche with `client.cliche(config_id="cfg-...")`; a `config_id` passed to `extract()` overrides the bound one.

**Precedence:** anything you pass inline wins over the config. If you provide both a schema (via `cliche(Model)`) and a `config_id`, your inline schema is used and the config fills the remaining gaps (mode, artifact, BYOK). Re-publish the config in ClicheFactory for edits to take effect.

#### Find a config's ID

List the configs published for your API key's account, newest first, instead of copying `cfg-...` from the web app:

```python
for cfg in client.configs():
    print(cfg.config_id, cfg.name, cfg.extraction_mode, cfg.has_schema)

cfg = client.config("cfg-8e42...")   # one config, with the schema it extracts
cfg.json_schema                       # dict, or None when a trained model brings its own
```

`configs()` returns `Config` models; `config()` returns a `ConfigDetail` (the same fields plus `json_schema`). Neither ever returns your model key: `has_byok_key` says whether the config has one. Revoked configs are not listed. Both are async too (`configs_async()`, `config_async()`); service mode only, not billed.

| Error | `info.code` | When |
| --- | --- | --- |
| `NotFoundError` | `config.not_found` | `config(id)`: no published config with that ID in your account. An unknown ID, a revoked config and another account's config all look the same, on purpose. |
| `ConfigurationError` | `config.no_configs` | The API key is the admin key, which has no configs of its own. Use a tenant's key. |
| `ConfigurationError` | `config.invalid_id` | `config("")`: an empty ID; nothing is sent. |
| `AuthenticationError` | `auth.invalid_api_key` | The API key is invalid. |

From the command line:

```bash
clichefactory configs                              # ID, name, mode, schema, BYOK, last publish
clichefactory extract invoice.pdf --config-id cfg-8e42...           # extract with it
clichefactory extract-batch *.pdf --config-id cfg-8e42... -o out.json
clichefactory configs cfg-8e42... -o schema.json   # the config's schema
clichefactory configs cfg-8e42... --json           # the whole config
```

`--config-id` runs on the service whatever your default mode is, and the config
brings its own model and key: a default model from `clichefactory configure
--local` or `LLM_MODEL_NAME` is not sent. `--schema`, `--extraction-mode` and
`--model` passed with it override the config, as in the SDK.

### Draft a schema from a description

No schema yet? Say what you want from your documents, in any language, and the
service drafts one (service mode only):

```python
from clichefactory import factory

client = factory(api_key="cliche-...")

draft = client.draft_model("Carrier invoices: number, date, total, and the line items")
print(draft.summary)
for note in draft.notes:                 # what the draft assumed, or could not express
    print(note.kind, note.field, note.message)

data = client.cliche(draft.json_schema).extract(file="invoice.pdf")  # -> dict

# To change it, describe the change and pass the draft back:
draft = client.draft_model("Also the VAT number", current_model=draft)
```

`draft.json_schema` goes to extraction unchanged; `draft.model` is the same
schema in ClicheFactory's editor format. Read the notes before a large batch.
Each draft is one flat charge (a free page, if any are left). A description that
cannot become a valid schema raises `ModelDraftError` (`draft.invalid`, with the
problems in the hint) and is not billed. Asking again with the same arguments
within 24 hours returns the same draft without a second charge. With a BYOK
`model=` and key on the client, the draft runs on your model.

From the command line:

```bash
clichefactory draft "invoices from our carriers: number, date, total, line items" \
  -o schema.json --save-model model.json      # notes go to stderr
clichefactory draft "also the VAT number" --refine model.json -o schema.json --save-model model.json
clichefactory extract invoice.pdf --schema schema.json
```

### Customise: review samples, then train

When extraction works but is not accurate enough on your documents, have
someone who knows them review prefilled samples, then train on what they
confirmed. The result is a `config_id` for production.

```python
import os
from pathlib import Path

# 20 to 50 documents like the ones you extract from (at most 100).
batch = client.create_review_batch(
    files=sorted(Path("samples").glob("*.pdf")), schema=Invoice, name="Carrier invoices"
)
print(batch.review_url)  # for the reviewer: no account needed

# Later: at least 10 saved with "Save and complete" (20+ is better).
print(client.review_batch(batch.batch_id).items)

run = client.start_training(
    batch.batch_id,
    llm={"provider_model": "openai/gpt-4o-mini", "api_key": os.environ["OPENAI_API_KEY"]},
)
run = client.wait_for_training(batch.batch_id, run.training_id)  # tens of minutes
print(run.scores.untrained, run.scores.trained)
data = client.cliche(Invoice).extract(file="invoice.pdf", config_id=run.config_id)
```

- The schema can also be a `draft.model` (`model=`) or a saved config
  (`config_id=`); local files are uploaded first, or pass `file_uris=`.
- Prefilling is billed as extraction. A run that succeeds is billed the flat
  BYOK training fee, and the model calls go to your own key. Training needs a
  paid account.
- The model key (`openai/`, `anthropic/` or `gemini/`) is a `SecretStr` from
  here on: never in a repr, an error or a log line. It is saved, encrypted, in
  your key library in the web app, and the trained config keeps its own copy:
  to stop a published `config_id` using it, unpublish the config or publish it
  again with another key.
- One run per batch at a time, and one API-started run per account:
  `TrainingInProgressError` names the running one (`training_id`). Fewer than
  10 reviewed documents raises `NotEnoughReviewedError`.
- Each `create_review_batch()` and `start_training()` gets a fresh
  `Idempotency-Key`, reused for the SDK's own retries; pass `idempotency_key=`
  to make your own retries return the same batch or run.

## Coding agents

Using Claude Code or another coding agent to integrate ClicheFactory? Give it
the skill, which tells it how to call the API or this SDK (drafting a schema,
saved configs, batches and emails, what to do when an extraction fails):

```bash
clichefactory skill        # writes .claude/skills/clichefactory-api/ in this project
```

`--dir` writes it elsewhere, for agents that look in another place. The same
skill is in this repository under [`skills/clichefactory-api/`](skills/clichefactory-api/).
It is generated from `clichefactory/agent_docs/`, the one source for what
agents read about ClicheFactory: the same workflows are in
[llms.txt](https://clichefactory.com/llms.txt) and the MCP server's skills.

## Extraction modes

| Mode | Local | Service | Description |
|------|-------|---------|-------------|
| `None` (default) | yes | yes | Parse document -> markdown -> LLM extraction |
| `"fast"` | yes | yes | Send raw file bytes directly to LLM (no OCR) |
| `"trained"` | - | yes | Uses a trained artifact (DSPy `BaseExtractor` on OCR text). Trained via ClicheFactory (BYOK). |
| `"robust"` | - | yes | Two-stage extract + verify |
| `"robust-trained"` | - | yes | Trained extract + verify; **artifact must be trained for verification** |

```python
invoice = c.extract(file="/path/to/invoice.pdf", mode="robust")
```

## Document to markdown

Convert any supported file to a structured markdown representation.

```python
doc = client.to_markdown(file="invoice.pdf")
print(doc.get_markdown())
print(doc.get_pages())
```

Service mode (set `mode="service"` on the call; it is separate from `factory(mode=...)`):

```python
doc = client.to_markdown(file="invoice.pdf", mode="service")

# Fast mode (VLM-only, no parser pipeline)
doc = client.to_markdown(file="invoice.pdf", mode="service", parser="fast")
```

The returned document object provides:
- `get_markdown()` — full markdown text
- `get_plain_text()` — plain text without formatting
- `get_pages()` — list of page objects
- `get_sections()` — list of section objects
- `get_tables()` — list of table objects
- `get_images()` — list of image objects

Not every pipeline has all of these options.

## Batch operations

Process multiple files concurrently with configurable parallelism.

### Batch extraction

```python
results = c.extract_batch(
    files=["./data/doc1.pdf", "./data/doc2.pdf", "./data/doc3.pdf"],
    max_concurrency=5,
    mode="fast",
)
for invoice in results:
    print(invoice.vendor_name, invoice.total_with_vat)
```

### Batch markdown

```python
docs = client.to_markdown_batch(
    files=["a.pdf", "b.pdf", "c.pdf"],
    max_concurrency=5,
)
for doc in docs:
    print(len(doc.get_markdown()), "chars")
```

Service mode (presign + OCR on the server for each file):

```python
docs = client.to_markdown_batch(
    files=["a.pdf", "b.pdf"],
    mode="service",
    max_concurrency=5,
)
```

## Long documents (chunk + merge)

`Cliche.extract` is designed for documents that fit in one LLM context
window — in practice, roughly **up to ~20 pages** for dense text, more for
sparse layouts. For longer files, use `extract_long`, which:

1. Converts the document to markdown **once**.
2. Splits the markdown into chunks (by default: token-sized).
3. Extracts each chunk in parallel as a partial result.
4. Merges per-chunk values field-by-field using **resolvers** you declare.
5. Validates the merged dict against your Pydantic model, running the
   same coercion + `postprocess` pipeline as `extract`.

Every chunk is a separate `extract` call, so billing accrues per page
across all chunks. Trained artifacts and `mode="robust" / "robust-trained"`
are not supported in this SDK release.

### Basic usage

```python
from pydantic import BaseModel
from clichefactory import factory, Endpoint
from clichefactory.chunking import PageChunker
from clichefactory.resolvers import (
    concat_dedupe, first_non_null, last_non_null, sum_numeric,
)


class LineItem(BaseModel):
    description: str
    amount: float


class Invoice(BaseModel):
    invoice_number: str | None = None
    total: float | None = None
    customer_name: str | None = None
    line_items: list[LineItem] = []


client = factory(api_key="cliche-...", model=Endpoint(provider_model="openai/gpt-5"))

cliche = client.cliche(
    Invoice,
    resolvers={
        "invoice_number": first_non_null,
        "customer_name":  first_non_null,
        "total":          last_non_null,
        "line_items":     concat_dedupe(key="description"),
    },
)

result: Invoice = cliche.extract_long(
    file="big_invoice.pdf",
    chunker=PageChunker(pages_per_chunk=15, overlap_pages=1),
    max_concurrency=4,
)
```

### Chunkers

`clichefactory.chunking` ships three strategies:

| Chunker | When to use | Needs |
|---|---|---|
| `TokenChunker(max_tokens=..., overlap_tokens=...)` | Default. Works anywhere. | – |
| `PageChunker(pages_per_chunk=..., overlap_pages=...)` | Invoices, contracts, page-structured PDFs. | Page markers in the markdown (`<!-- cf:page N -->` / `<!-- page: N -->`). Falls back to token chunking and warns otherwise. |
| `HeadingChunker(max_tokens=..., min_heading_level=2)` | Manuals, long-form reports. | Markdown headings. |

You can also pass your own object implementing the `ChunkStrategy` protocol
(`async def chunks(markdown, meta) -> list[Chunk]`).

### Resolvers

A resolver reduces one field's per-chunk values to one final value. Built-ins
live in `clichefactory.resolvers`:

**Scalars**: `first_non_null`, `last_non_null`, `most_common`,
`pick_by_confidence`, `sum_numeric`, `max_numeric`, `min_numeric`.

**Collections**: `concat`, `concat_dedupe(key=...)`, `union_by(key)`.
`concat` also has a factory form for strings: `concat(separator="\n\n")`.

**LLM-backed** (opt-in, v1 stub falls back to `most_common`):
`llm_reconcile(instructions=..., model=...)`.

**Custom callables** follow the signature
`(list[FieldValue], ResolverContext) -> Any`:

```python
def pick_longest(values, ctx):
    non_null = [fv for fv in values if fv.value]
    return max(non_null, key=lambda fv: len(fv.value)).value if non_null else None


cliche.extract_long(file=..., resolvers={"description": pick_longest})
```

**String aliases** for config-driven use:

```python
resolvers = {
    "invoice_number": "first_non_null",
    "line_items":     "concat_dedupe_by=line_id",
    "notes":          "concat",
}
```

### Default policy

Any field without an explicit resolver is resolved by a per-JSON-type default:

- `type: array` → `concat` **with a `UserWarning`** telling you which field
  and how to override (`concat_dedupe(key=...)`).
- `type: string | number | integer | boolean | object` → `first_non_null`.

Warnings are intentionally loud so silent concatenation never surprises you.

### Debug / review surface

Pass `include_chunk_results=True` to get a `LongExtractionResult[T]`:

```python
detailed = cliche.extract_long(file="big.pdf", include_chunk_results=True)

detailed.value          # Invoice — the resolved, validated model
detailed.chunks         # tuple[Chunk, ...] — what got split
detailed.per_chunk      # tuple[Invoice | PartialExtraction | ..., ...]
detailed.per_field      # dict[str, tuple[FieldValue, ...]]
detailed.resolutions    # dict[str, ResolutionTrace] — which resolver won
detailed.cost           # {"by_chunk": [...], "num_chunks": N, "total_usd": ...}
detailed.warnings       # tuple[str, ...]
```

This is also the shape Emio needs if you ever build a long-doc review UI.

## Pricing, balance and cost (service mode)

Only `mode="service"` is billed; local runs never are. Extraction and
to-markdown are billed in credits per page, at a rate that depends on the
extraction mode and on whether you bring your own model key (BYOK). New
accounts get free extraction pages, which are used before any credits.

Current rates, and what counts as a page for each file type (for example, an
email is 1 page plus its attachments):
[clichefactory.com/developer/pricing](https://clichefactory.com/developer/pricing/).

### Balance

```python
client = factory(api_key="...")

bal = client.balance()
bal.balance_credits                        # 1240
bal.free_extraction_pages_remaining        # 0
bal.pages_remaining.extract["fast"].pages  # pages the balance still buys in fast mode
```

`pages_remaining` has `extract` and `extract_byok` (per mode: `"fast"`,
`"balanced"`, `"robust"`), plus `to_markdown` and `to_markdown_byok`. Each entry
has `credits_per_page` and `pages`. Use it to check you can afford a batch
before you start it.

### Cost of one extraction

```python
invoice, cost = client.cliche(Invoice).extract(file="invoice.pdf", return_cost=True)
cost.pages, cost.credits_used, cost.credits_per_page  # (2, 20, 10)
```

`credits_used` is 0 when free pages covered the call. `return_cost=True` also
works in `extract_batch`, where each item becomes a `(result, cost)` pair. It
needs service mode and `file=`; local and `text=` extractions raise, because
the platform bills nothing for them.

### CLI

```bash
clichefactory balance          # readable summary; --json for the full response
clichefactory configs          # your saved configs and their IDs
clichefactory extract invoice.pdf --config-id cfg-8e42... --show-cost   # cost on stderr
```

## Configuration

### `Endpoint` (BYOK LLM config)

```python
from clichefactory import Endpoint

model = Endpoint(
    provider_model="gemini/gemini-3-flash-preview",
    api_key="...",
    max_tokens=100000,
    temperature=1.0,
    num_retries=8,
    api_base=None,    # for Ollama: "http://localhost:11434"
)

client = factory(mode="local", model=model)
```

### Advanced multi-model overrides

Most users should set only `model`. If you need role-specific endpoints, override per role:

```python
client = factory(
    mode="service",
    api_key="cliche-...",
    model=Endpoint(provider_model="gemini/gemini-3-flash-preview", api_key="..."),  # extraction default
    ocr_model=Endpoint(provider_model="gemini/gemini-3-flash-preview", api_key="..."),  # optional
)
```

Per-call overrides are also available:

```python
invoice = c.extract(file="/path/to/invoice.pdf", model=Endpoint(...), ocr_model=Endpoint(...))
```

### `ParsingOptions`

Fine-grained control over local-mode document parsing. `ParsingOptions` only applies to local extraction — in service mode the platform selects the optimal parsing strategy and this parameter is ignored.

```python
from clichefactory import ParsingOptions

parsing = ParsingOptions(
    pdf_image_parser="docling",              # "docling", "docling_vlm", "ocr_llm", "vision_layout" (SaaS-only)
    pdf_fallback_to_ocr_llm=True,            # fall back to LLM OCR when local parser fails
    pdf_structured_fallback_to_image=False,   # retry structured PDFs as image-scanned on failure
    pdf_ocr_engine="rapidocr",               # "rapidocr", "tesseract", "easyocr"
    pdf_ocr_lang="eng",                      # language code(s), see OCR language section below
    use_ocr_llm_body=True,                   # use LLM for body text when parser supports it

    image_parser="rapidocr",                 # "rapidocr", "pytesseract", "docling", "ocr_llm"
    image_parser_fallback=True,              # fall back to ocr_llm on failure
    image_parser_lang="eng",                 # language code(s), see OCR language section below
)

client = factory(mode="local", model=model, parsing=parsing)
```

### Environment variables

For **local** runs, the primary extraction defaults are:

| Role | Variables | Notes |
|------|-----------|--------|
| Extraction LLM | `LLM_MODEL_NAME`, `LLM_API_KEY` | Also accepted: `MODEL_NAME` / `MODEL_API_KEY`, `EXTRACTION_LLM_MODEL_NAME` / `EXTRACTION_LLM_API_KEY`. **No implicit default model** — if unset, local extraction fails until you configure a model. |
| OCR LLM (optional) | `OCR_MODEL_NAME`, `OCR_MODEL_API_KEY` | Used when you set a separate OCR endpoint; otherwise OCR reuses the extraction model when your parsing options need an OCR LLM. Aliases include `OCR_LLM_MODEL_NAME` / `OCR_LLM_API_KEY` and `OCR_API_KEY`. |

Optional endpoints override extraction/OCR on `factory()` via `model` and `ocr_model`.

For **service** mode, the only URL-related environment variable is **`CLICHEFACTORY_API_URL`**, used to override the default `https://api.clichefactory.com` (e.g. for local development or a self-hosted ClicheFactory backend). An explicit `base_url=` on `factory()` wins over both.

### Ollama (local model inference)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama run llama3.2:1b
```

```python
client = factory(
    mode="local",
    model=Endpoint(provider_model="ollama/llama3.2:1b", api_key="", api_base="http://localhost:11434"),
)
```

Current scope: Ollama supports text extraction only (`extract(text=...)`). File parsing and OCR paths are not supported for Ollama.

## PDF parser selection

| Parser | Config value | Description |
|--------|-------------|-------------|
| Docling | `"docling"` | Local OCR + table structure via Docling (default). Full structured output. |
| VLM direct | `"fast"` extraction mode | Sends the whole PDF to the LLM. No layout structure, fastest. |
| Docling + VLM | `"docling_vlm"` | Docling for structure + per-page VLM refinement. |
| OCR LLM | `"ocr_llm"` | Per-page VLM OCR for scanned/image PDFs. |
| Vision Layout | `"vision_layout"` | More performant layout detection. **SaaS-only**. |

Set via `ParsingOptions(pdf_image_parser=...)` or on `factory(parsing=...)`.

### OCR LLM fallback for Docling-based parsers

Docling-based parsers can fall back to **OCR LLM** (your configured vision-capable model) when Docling produces empty or degenerate output. Controlled by `pdf_fallback_to_ocr_llm` (default `True`). That path requires a configured OCR LLM (or the same model as extraction).

### Parallel OCR LLM refinement calls

VLM-oriented parsers (e.g. `docling_vlm`) can issue multiple parallel **OCR LLM** calls per document (per-page or per-table) to keep latency under control.

## ClicheFactory UI integration

Documents extracted via the SDK appear in [ClicheFactory](https://ClicheFactory.com) **only when
you set both `project` and `task`** on the factory. Documents without explicit
scope are extraction-only and won't appear in the ClicheFactory UI.

```python
from clichefactory import factory

client = factory(
    api_key="cliche-...",
    project="42",   # ClicheFactory Project ID (visible in URL: /projects/42/)
    task="108",      # ClicheFactory Batch ID (visible in URL: /batch/108/)
)

# Extractions will appear under that project/batch in ClicheFactory
result = client.cliche(MySchema).extract(file="document.pdf")
```

Documents sync automatically every ~30 minutes, or immediately via the
"Sync from SDK" button in the ClicheFactory UI.

If you omit `project`/`task`, extraction works normally — your data just
won't be visible in ClicheFactory.

**Tenant id (HTTP APIs):** User API keys resolve to a **tenant id** stored with the key (typically your ClicheFactory user id as a string, e.g. `"1"`). Envelope `tenant_id="default"` is rewritten server-side to that tenant for inference. When calling ClicheFactory REST endpoints directly (e.g. listing documents), pass **`tenant_id` matching your key's tenant**, not the literal string `"default"`, or the request will be rejected.

## OCR language configuration

Languages are specified using **Tesseract format** everywhere — the SDK converts internally for each engine. Use `+` to combine multiple languages (e.g. `"slv+eng"` for Slovenian + English).

```python
parsing = ParsingOptions(
    pdf_ocr_lang="deu+eng",     # German + English for PDFs
    image_parser_lang="fra",    # French for images
)
```

The default language is `"eng"` (English).

### How languages work per OCR engine

| Engine | Config value | Language handling | System dependency |
|--------|-------------|-------------------|-------------------|
| **Tesseract** | `pdf_ocr_engine="tesseract"` / `image_parser="pytesseract"` | Uses Tesseract format directly (`"slv+eng"`). Requires matching `.traineddata` files under `$TESSDATA_PREFIX`. | Tesseract binary on `PATH` |
| **RapidOCR** | `pdf_ocr_engine="rapidocr"` / `image_parser="rapidocr"` | Maps language to a script family (e.g. `"eng"` → English model, `"deu"` → Latin model). No per-language model download needed. | None (pure Python, ONNX) |
| **EasyOCR** | `pdf_ocr_engine="easyocr"` / `image_parser="easyocr"` | Converts to ISO 639-1 codes (e.g. `"eng"` → `"en"`, `"deu"` → `"de"`). Downloads per-language models on first use. | None (pure Python, PyTorch) |
| **Docling** | `image_parser="docling"` | Uses Docling's built-in image conversion. No language parameter. | None |
| **OCR LLM** | `image_parser="ocr_llm"` | VLM-based — the model handles language detection automatically. | Configured `ocr_model` |

### Common language codes

| Language | Code | Notes |
|----------|------|-------|
| English | `eng` | Default |
| German | `deu` | |
| French | `fra` | |
| Spanish | `spa` | |
| Italian | `ita` | |
| Slovenian | `slv` | |
| Polish | `pol` | |
| Russian | `rus` | Cyrillic script |
| Chinese (Simplified) | `chi_sim` | |
| Japanese | `jpn` | |
| Korean | `kor` | |
| Arabic | `ara` | RTL script |

Multi-language example: `"slv+eng"` (Slovenian + English), `"deu+fra"` (German + French).

### RapidOCR script families

RapidOCR operates at the script level, not individual languages. Multiple Latin-script languages (German, French, Slovenian, etc.) all map to the `latin` model. The SDK handles this mapping automatically — you still specify languages in Tesseract format.

| Script family | Covers |
|--------------|--------|
| `en` | English (dedicated model) |
| `latin` | German, French, Spanish, Italian, Slovenian, Polish, etc. |
| `cyrillic` | Russian, Ukrainian, Bulgarian, Serbian |
| `ch` | Chinese (Simplified) |
| `japan` | Japanese |
| `korean` | Korean |
| `arabic` | Arabic |
| `devanagari` | Hindi, Bengali |

## Local parsing dependencies

### DOC/ODT conversion

For legacy Office files (`.doc`, `.odt`), the parser converts files to PDF first, then processes them through the PDF pipeline.

This requires LibreOffice on the host if you run it locally and not in service mode:

- `LibreOffice` (`soffice`) handles both `.doc` and `.odt` natively. Install `libreoffice-core` + `libreoffice-writer` (Linux) or the LibreOffice app (macOS) and make sure `soffice` is on PATH.
- `pandoc` is supported as a best-effort fallback for hosts that ship pandoc but not LibreOffice. Not required for the default install.

If neither tool is available, `.doc` / `.odt` parsing raises a clear runtime error pointing you at the missing binary.

### Tesseract OCR

If using a Docling Tesseract-based OCR engine, ensure:

- Tesseract is installed and on `PATH`
- The language data directory is configured via `TESSDATA_PREFIX`

```bash
# macOS with Homebrew
export TESSDATA_PREFIX="/opt/homebrew/opt/tesseract/share/tessdata"
```

Languages configured in `pdf_ocr_lang` must have matching `.traineddata` files under `$TESSDATA_PREFIX`.

### RapidOCR font

Docling uses RapidOCR which may try to download a font (FZYTK.TTF) at runtime. Set a local font path to avoid this:

```bash
export DOCLING_OCR_FONT_PATH="/path/to/a/unicode.ttf"
```

On macOS, a system font is usually available automatically when this variable is unset.
On Linux/Windows or restricted environments, setting `DOCLING_OCR_FONT_PATH` is recommended.

## Supported file types

| Extension(s) | Parser | Notes |
|-------------|--------|-------|
| `.pdf` | PdfRouterParser | Classifies structured vs scanned, routes accordingly |
| `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.bmp` | ImageRouterParser | Routes to configured image parser |
| `.docx` | DocxParser | Via Docling |
| `.doc`, `.odt` | DocParser|
| `.xlsx` | XlsxParser |
| `.csv` | CsvParser | Auto-detect delimiter and header |
| `.eml` | EmlParser | Body plus each attachment, parsed once; forwarded emails parsed as emails; small inline signature images skipped |
| `.txt`, `.md` | TextParser | Passthrough with encoding detection |
