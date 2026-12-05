# Changelog

All notable changes to `clichefactory` are documented in this file.

## [0.15.0] — 2026-12-05

### Added

- **Customise: review batches and training** (service mode). Sample documents
  go into a review batch, a person who knows them reviews the prefilled values
  at a link with no account, and a model is trained on what they confirmed,
  with your own model key. The result is a `config_id` for production.
  ([#25](https://github.com/ClicheFactory/clichefactory-sdk/issues/25))
  - `client.create_review_batch(files=... | file_uris=..., schema=... |
    model=... | config_id=..., name=None)` returns a `ReviewBatch` with
    `batch_id`, `review_url` and `status`. Local files are uploaded first.
  - `client.review_batch(batch_id)`: `status`, `review_url` and `items`
    (`total`, `prefilled`, `failed`, `reviewed`, `corrected`).
  - `client.start_training(batch_id, llm=None)` returns a `Training`. `llm` is
    a `TrainingModel`, an `Endpoint` or a dict with `provider_model`
    (`"openai/gpt-4o-mini"`; `openai/`, `anthropic/` or `gemini/`), `api_key`,
    and optionally `max_tokens` and `temperature`. Leave it out when the batch
    came from a `config_id` with a model key.
  - `client.training(batch_id, training_id)`: `status`, `progress`, `error`,
    `scores.untrained`, `scores.trained` and `config_id`.
  - `client.wait_for_training(batch_id, training_id)` reads the run about once
    a minute until it has failed (`TrainingError`, `training.failed`) or has
    succeeded **and** its config is published. Publishing can lag the run, so
    a `succeeded` run without a `config_id` is waited on for up to
    `publish_timeout` seconds.
  - Each has an `_async` twin.
- **Typed refusals.** `TrainingInProgressError` (`training.batch_busy`,
  `training.account_busy`) with the running `training_id`;
  `NotEnoughReviewedError` with `reviewed` and `required`; `ReviewBatchError`
  for a refused batch; `TrainingError` for the rest. The account-busy `429` is
  not retried: it means "wait for that run", not "resend".
- **The model key never shows.** `TrainingModel.api_key` is a `SecretStr`, an
  invalid `llm` is refused naming fields only, and no request body goes into
  an error or a log line.
- **Agent docs: the `customise` workflow**, after the saved-config one: when to
  suggest it, that the review link is for a person and never for the agent,
  that only *Save and complete* counts, the limits, what happens to the key,
  and reporting the scores honestly. Four operations for every surface:
  `create_review_batch`, `get_review_batch`, `start_training`, `get_training`
  (the MCP tools get the same names; `start_training` takes no key there, the
  MCP server reads it from its environment), plus `wait_for_training` in
  Python.

### Changed

- **The contract check reads nested names and every success status.**
  `check_rest` reads `202` answers too, and follows dotted names
  (`llm.api_key`, `scores.trained`) through `$ref`, `anyOf` and arrays;
  `check_python` follows them through the models; nested JSON keys in a
  `curl -d` example are checked under an object that declares its properties.
- `Endpoint.api_key` is left out of `repr()`.
- `tests/fixtures/public_openapi.json` refreshed from FactoryServer, with the
  review-batch routes.

### Downstream

Each fails its drift test until done: Emio (bump the pin, `manage.py
render_agent_docs`), FactoryServer (bump the pin and lock; its contract test
then covers the workflow), clichefactory-mcp (bump the pin with the four tools,
ClicheFactory/clichefactory-mcp#14).

## [0.14.0] — 2026-12-03

### Added

- **CLI: extract with a saved config.** `clichefactory extract --config-id
  cfg-...` and `extract-batch --config-id cfg-...` extract with a config
  published in the web app, which brings the schema, extraction mode, trained
  model and model key, so `--schema` is no longer required. `--schema`,
  `--extraction-mode` and `--model` passed with it override the config, as in
  `extract(config_id=...)`. A config is resolved by the service, so
  `--config-id` runs in service mode whatever the configured default is, and
  `--mode local` with it is an error.

### Changed

- With `--config-id`, the CLI sends a model only when `--model` is given. A
  default model from `clichefactory configure --local`, `LLM_MODEL_NAME` or
  `CLICHEFACTORY_LLM_MODEL_NAME` would otherwise replace the config's own model.
  Extractions without `--config-id` are unchanged.

## [0.13.0] — 2026-12-02

### Added

- **Agent docs, written once** (`clichefactory.agent_docs`). The workflows an
  agent follows (draft a schema then extract, a saved config for production,
  batches and emails, what to do when an extraction fails) and the shared
  reference (how schemas behave, which files are read) are Markdown in the
  package. They name operations instead of spelling calls, and `render()`
  writes them for one surface: REST, this SDK, or the MCP server's tools.
  Emio's `llms.txt` and clichefactory-mcp's skill files are generated from
  them, each with a test that fails when its copy is stale.
  ([#18](https://github.com/ClicheFactory/clichefactory-sdk/issues/18))
- **Checked against what exists.** `check_rest(openapi)` checks every
  endpoint, parameter and response field the docs name, and every `curl`
  example, against FactoryServer's public OpenAPI schema; `check_python()`
  checks the SDK calls and the Python examples' arguments against this
  package; `check_mcp(tools)` checks the MCP tools. A workflow cannot name a
  parameter that does not exist.
- **A skill for coding agents:** `clichefactory skill` writes
  `.claude/skills/clichefactory-api/` (`SKILL.md`, `rest.md`, `python.md`)
  into a project, so Claude Code or another agent knows how to call the API or
  the SDK. It is what REST and Python users get in place of the MCP server's
  tool descriptions. `--dir` writes it elsewhere; `--print rest|python|mcp`
  prints one surface's workflows. The same skill is in this repo under
  `skills/clichefactory-api/`.

## [0.12.0] — 2026-12-02

### Added

- **List and read saved configs:** `client.configs()` (and `configs_async`)
  returns the configs published in the web app for the API key's account, as
  `Config` models, newest publish first; revoked configs are left out. Each has
  `config_id` (to pass to `extract(..., config_id=...)`), `name`,
  `extraction_mode`, `has_schema`, `artifact_id`, `model_name`, `has_byok_key`,
  `max_tokens`, `temperature`, `allow_partial`, `created_at` and `updated_at`.
  The model key is never returned. Service mode only, not billed.
- **`client.config(config_id)`** (and `config_async`) returns one config as a
  `ConfigDetail`: the same fields plus `json_schema`, the schema an extraction
  with it returns (`None` when the config has none).
- **`NotFoundError`** (code `config.not_found`): `client.config()` raises it for
  an unknown or revoked ID, or one from another account; the service does not
  tell these apart. An admin key raises `ConfigurationError`
  (`config.no_configs`), an invalid key `AuthenticationError`.
- **CLI `clichefactory configs`:** lists your configs (ID, name, mode, whether
  it has a schema or your model key, last publish). `clichefactory configs
  <config_id>` shows one: its settings on stderr and its schema on stdout, or in
  a file with `-o`, ready for `extract --schema`. `--json` prints the full
  response.

## [0.11.0] — 2026-12-01

### Added

- **Draft a schema from a description:** `client.draft_model(description)`
  (and `draft_model_async`) calls the service's `POST /v1/models/draft` and
  returns a `ModelDraft`: `json_schema` to extract with unchanged, `model` (the
  editor format), `summary`, `notes` to review before a large batch, `language`
  and `credits_used`. Pass `current_model=` (a `ModelDraft` or its `.model`) to
  change an earlier draft instead of starting over. Service mode only; one flat
  charge per draft. A BYOK `model=` with a key on the client drafts on that
  model. Retries reuse one idempotency key, so a lost response is never billed
  twice, and the same request within 24 hours replays the same draft.
- **`ModelDraftError`** for a draft that does not come back: `draft.invalid`
  (the description could not become a valid schema; not billed; the problems
  are in the hint), `draft.insufficient_credits` and `draft.rejected`.
- **CLI `clichefactory draft "<description>"`:** prints the schema (or writes
  it with `-o` for `extract --schema`) and the summary and notes to stderr.
  `--save-model` keeps the draft's model and `--refine` changes it; `--json`
  outputs the whole draft; `--model` / `--model-api-key` draft on your own key.

## [0.10.0] — 2026-11-23

Same as 0.10.0rc1, which was tested on the ClicheFactory dev environment,
plus allowed values on BatchConfig text fields.

### Added

- **`enum` in schemas is kept.** A JSON Schema property with `enum` becomes a
  field that only accepts those values (`Literal[...]`): the model is shown the
  list, and any other value fails validation. Works on plain fields, on list
  items and in nested models.
- **Value constraints are enforced.** `pattern`, `minLength` / `maxLength` and
  `minimum` / `maximum` become Pydantic constraints, so a value that breaks one
  fails validation. With `allow_partial`, that is a partial result whose
  `validation_errors` name the field. Patterns match anywhere unless anchored,
  as in JSON Schema. A malformed pattern or bound raises `ValueError` naming
  the field. `exclusiveMinimum` / `exclusiveMaximum` are still ignored, because
  Gemini rejects them in a response schema.
- **Boolean fields.** `"type": "boolean"` in a JSON Schema, and `"boolean"` in
  a BatchConfig, come back as Python `True` / `False` (JSON `true` / `false`
  from the REST API), never as the strings "yes" / "no". An optional boolean
  the document doesn't answer is `None`.
- **Allowed values on BatchConfig text fields:** `"enum": [...]` on a `text`
  field becomes the property's `enum`. Values are trimmed; an enum on another
  field type, empty strings or duplicates raise `ValueError`.

### Changed

- **Field descriptions reach the model in local mode.** A BatchConfig field's
  `description`, and a JSON Schema property's `description`, are now attached to
  the Pydantic field, as the ClicheFactory service already did.
- **Unknown BatchConfig field types raise `ValueError`** instead of silently
  becoming text.
- **Anthropic and OpenAI:** schema keywords their structured outputs reject
  (Anthropic: `pattern`, length and numeric bounds; OpenAI: length bounds) are
  moved into the field description as a hint instead of failing the call. The
  reply is still validated against the full schema. Schemas without these
  keywords are sent exactly as before.

### Internal

- `clichefactory._schema` matches `clichefactory_internal.contracts.model_schema`
  again; `clichefactory._engine.contracts.model_schema` re-exports it instead of
  keeping a second copy.

## [0.10.0rc1] — 2026-11-23

Release candidate: install it with `pip install clichefactory==0.10.0rc1`.

### Added

- **`enum` in schemas is kept.** A JSON Schema property with `enum` becomes a
  field that only accepts those values (`Literal[...]`): the model is shown the
  list, and any other value fails validation. Works on plain fields, on list
  items and in nested models.
- **Value constraints are enforced.** `pattern`, `minLength` / `maxLength` and
  `minimum` / `maximum` become Pydantic constraints, so a value that breaks one
  fails validation. With `allow_partial`, that is a partial result whose
  `validation_errors` name the field. Patterns match anywhere unless anchored,
  as in JSON Schema. A malformed pattern or bound raises `ValueError` naming
  the field. `exclusiveMinimum` / `exclusiveMaximum` are still ignored, because
  Gemini rejects them in a response schema.
- **`boolean` fields in a BatchConfig** (`"type": "boolean"`) map to a JSON
  Schema boolean.

### Changed

- **Field descriptions reach the model in local mode.** A BatchConfig field's
  `description`, and a JSON Schema property's `description`, are now attached to
  the Pydantic field, as the ClicheFactory service already did.
- **Unknown BatchConfig field types raise `ValueError`** instead of silently
  becoming text.
- **Anthropic and OpenAI:** schema keywords their structured outputs reject
  (Anthropic: `pattern`, length and numeric bounds; OpenAI: length bounds) are
  moved into the field description as a hint instead of failing the call. The
  reply is still validated against the full schema. Schemas without these
  keywords are sent exactly as before.

### Internal

- `clichefactory._schema` matches `clichefactory_internal.contracts.model_schema`
  again; `clichefactory._engine.contracts.model_schema` re-exports it instead of
  keeping a second copy.

## [0.9.0] — 2026-11-14

Same code as 0.9.0rc1, which was tested on the ClicheFactory dev environment.

### Added

- **Balance:** `client.balance()` / `balance_async()` return the credit balance
  of the API key's account (`GET /v1/billing/balance`): credits, free
  extraction pages left, and how many pages the balance still buys per
  extraction mode and for to-markdown. Service mode only.
- **Cost of an extraction:** `extract(..., return_cost=True)` returns
  `(result, ExtractionCost)` with `pages`, `credits_used` and
  `credits_per_page`. Without the flag, `extract()` returns what it always
  did. Service mode with `file=` only; local and `text=` extractions raise.
- **CLI:** `clichefactory balance` (`--json` for the full response), and
  `clichefactory extract --show-cost`, which prints the cost to stderr and
  leaves the JSON on stdout unchanged.
- New public types: `Balance`, `PagesRemaining`, `PagesAtRate`, `ExtractionCost`.

### Changed

- **Emails: each attachment is parsed once.** A forwarded email
  (`message/rfc822`) is now parsed as an email whether or not it has a
  filename. Before, its attachments were parsed twice when it had a filename,
  and its text was dropped when it didn't.
- **Signature images are skipped:** small inline images with a Content-ID
  (logos in signatures, under 20 KB) are no longer OCR'd or sent to the model.
- When an email's own body is HTML only, it is no longer replaced by the text
  of a forwarded email.
- The rule for which parts of an email are documents is
  `iter_document_parts` (`clichefactory._engine.parsers.parser_utils.eml_utils`).
  The ClicheFactory service will use the same function to bill emails, so
  what is read and what is billed stay the same.

### Internal

- Tests run on every PR (Python 3.12 and 3.13); releases are published to
  PyPI by GitHub Actions from version tags (see `RELEASE.md`).

## [0.9.0rc1] — 2026-11-13

Release candidate: install it with `pip install clichefactory==0.9.0rc1`.

### Added

- **Balance:** `client.balance()` / `balance_async()` return the credit balance
  of the API key's account (`GET /v1/billing/balance`): credits, free
  extraction pages left, and how many pages the balance still buys per
  extraction mode and for to-markdown. Service mode only.
- **Cost of an extraction:** `extract(..., return_cost=True)` returns
  `(result, ExtractionCost)` with `pages`, `credits_used` and
  `credits_per_page`. Without the flag, `extract()` returns what it always
  did. Service mode with `file=` only; local and `text=` extractions raise.
- **CLI:** `clichefactory balance` (`--json` for the full response), and
  `clichefactory extract --show-cost`, which prints the cost to stderr and
  leaves the JSON on stdout unchanged.
- New public types: `Balance`, `PagesRemaining`, `PagesAtRate`, `ExtractionCost`.

### Changed

- **Emails: each attachment is parsed once.** A forwarded email
  (`message/rfc822`) is now parsed as an email whether or not it has a
  filename. Before, its attachments were parsed twice when it had a filename,
  and its text was dropped when it didn't.
- **Signature images are skipped:** small inline images with a Content-ID
  (logos in signatures, under 20 KB) are no longer OCR'd or sent to the model.
- When an email's own body is HTML only, it is no longer replaced by the text
  of a forwarded email.
- The rule for which parts of an email are documents is
  `iter_document_parts` (`clichefactory._engine.parsers.parser_utils.eml_utils`).
  The ClicheFactory service will use the same function to bill emails, so
  what is read and what is billed stay the same.

### Internal

- Tests run on every PR (Python 3.12 and 3.13); releases are published to
  PyPI by GitHub Actions from version tags (see `RELEASE.md`).

## [0.8.0] — 2026-07-22

### Changed

- **`to_markdown()` service mode no longer accepts a parser choice.** Like
  `extract()`, the platform now auto-selects the parsing strategy in service
  mode: "nice" PDFs (extractable text) skip the LLM via the classifier, while
  scanned PDFs and images use the platform-default OCR strategy. The
  `pdf_image_parser` and `image_parser` fields of `ParsingOptions` are ignored
  in service mode (a `UserWarning` is emitted when they are set) and are no
  longer sent in the request. The orthogonal knobs — `pdf_fallback_to_ocr_llm`,
  `pdf_ocr_engine`, `pdf_ocr_lang`, `use_ocr_llm_body`, `image_parser_fallback`,
  `image_parser_lang` — are still honored. **Local mode is unchanged**: full
  `ParsingOptions` control (including parser selection) still applies there.

### Note

- `to_markdown()` is billed by the ClicheFactory service (flat per page). Use a
  service that supports to-markdown billing.

## [0.7.0] — 2026-06-15

Stable release of the saved-config feature first shipped in `0.7.0rc1`.
Requires a ClicheFactory service that supports saved-config references.

### Added

- **Saved configs (`config_id`) in `extract()`.** Reference a config you
  published in [ClicheFactory](https://clichefactory.com) (schema, mode,
  trained artifact, BYOK model/key) by id — no need to repeat those settings
  in code (service mode only).
  - Typed: `client.cliche(Invoice).extract(file=..., config_id="cfg-...")`
    returns an `Invoice`; the config fills whatever you didn't pass inline.
  - Schemaless: `client.cliche().extract(file=..., config_id="cfg-...")`
    returns the raw result `dict` (the config supplies the schema).
  - `client.cliche(config_id="cfg-...")` binds a config to a cliche; a
    `config_id` passed to `extract()` overrides the bound one.
  - Precedence: inline values (schema, mode, model) always win over the
    config; it only fills the gaps.

### Changed

- `client.cliche(schema=...)` is now optional — omit it for schemaless
  config-driven extraction. Existing calls that pass a schema are unaffected.

## [0.7.0rc1] — 2026-06-14

Pre-release. Install with `pip install clichefactory==0.7.0rc1`; the default
`pip install clichefactory` stays on the latest stable. Requires the
ClicheFactory service to support saved-config references (rolling out
alongside this release).

### Added

- **Saved configs (`config_id`) in `extract()`.** Reference a config you
  published in [ClicheFactory](https://clichefactory.com) (schema, mode,
  trained artifact, BYOK model/key) by id — no need to repeat those settings
  in code (service mode only).
  - Typed: `client.cliche(Invoice).extract(file=..., config_id="cfg-...")`
    returns an `Invoice`; the config fills whatever you didn't pass inline.
  - Schemaless: `client.cliche().extract(file=..., config_id="cfg-...")`
    returns the raw result `dict` (the config supplies the schema).
  - `client.cliche(config_id="cfg-...")` binds a config to a cliche; a
    `config_id` passed to `extract()` overrides the bound one.
  - Precedence: inline values (schema, mode, model) always win over the
    config; it only fills the gaps.

### Changed

- `client.cliche(schema=...)` is now optional — omit it for schemaless
  config-driven extraction. Existing calls that pass a schema are unaffected.

## [0.6.2] — 2026-05-18

### Changed

- Update package repository metadata to point at the public
  `ClicheFactory/clichefactory-sdk` GitHub repository.

## [0.6.1] — 2026-05-14

### Fixed

- **`XlsxParser` and `DocxParser` could not be instantiated through
  `MediaParserRegistry`.** `MediaParserRegistry.create_parser` always
  forwards `media_parser_registry=<self>` to the parser constructor so
  parsers that need to resolve sibling parsers (PDF, EML attachments)
  can do so. `XlsxParser.__init__` and `DocxParser.__init__` did not
  accept that kwarg, so any consumer that built parsers through the
  registry (i.e. the canonical `MediaRouter` path) crashed with
  `TypeError: __init__() got an unexpected keyword argument
  'media_parser_registry'` the moment an `.xlsx` or `.docx` arrived.
  Both constructors now accept `**kwargs` and forward through to
  `MediaParser.__init__`, matching the rest of the parser family
  (`CsvParser`, `TextParser`, `DocParser`, `EmlParser`,
  `PdfRouterParser`). A regression test (`tests/test_media_parser_registry.py`)
  round-trips every parser through `create_parser` so this signature
  drift can't recur silently.

### Changed

- **`.odt` parsing now goes through LibreOffice (`soffice`), not
  pandoc.** `office_converter` previously required pandoc for `.docx`
  and `.odt` and only fell back to `soffice` for legacy `.doc`. In
  practice `.docx` never hit this path (Docling handles it directly via
  `DocxParser`), and pandoc is heavier to install than LibreOffice
  while covering the same legacy office formats less reliably.
  `convert_office_bytes_to_pdf_bytes` / `convert_office_to_pdf_path`
  now route both `.doc` and `.odt` through `soffice --headless`. Pandoc
  remains supported as a best-effort fallback if a host has pandoc but
  no LibreOffice, but it is no longer a hard runtime requirement of
  the default installation.
- `clichefactory doctor` reflects the new contract: `soffice` is the
  required binary for `.doc` / `.odt`, `pandoc` is reported as
  informational only.

## [0.6.0] — 2026-05-11

### Fixed

- **In-flight 409s no longer surface as opaque `ParsingError` /
  `ExtractionError` / `UploadError`.** The service deduplicates requests
  by `(tenant_id, idempotency_key, endpoint)` and returns HTTP 409 with
  a `Retry-After` header while a previous attempt is still being
  processed. The retry layer used to bail immediately on 409 because
  it wasn't in `RETRY_STATUS`, so re-running a script before the
  original OCR / extract job finished (or recovering from a transport
  hiccup that left the server still working) would fail with a generic
  HTTP error and no guidance. The retry helper now detects the
  "already in flight" variant of 409 — either by the `Retry-After`
  header or a structured `{"error": "already_in_flight"}` response body
  — and polls with a separate, more generous attempt budget
  (`DEFAULT_IN_FLIGHT_MAX_ATTEMPTS = 6`, cap `60 s`) so it actually
  outlasts real multi-minute jobs and replays once they complete.
  Plain 409s without these markers (e.g. an idempotency-key
  fingerprint mismatch) still fail fast.

### Added

- `clichefactory.AlreadyInFlightError` — typed error raised when
  polling exhausts the in-flight retry budget but the server is still
  processing an identical request. Carries
  `code="service.already_in_flight"`, `retryable=True`, and a hint
  with the server's last `Retry-After`. Re-running the same call later
  is safe: the SDK derives the idempotency key from the request body,
  so the server will replay the original response.
- `clichefactory._retry.is_in_flight_conflict(response)` helper for
  callsites that need to branch on this specific 409 variant.
- Tunables on `request_with_retries`: `in_flight_max_attempts` and
  `in_flight_retry_after_cap_s` (separate from the transient
  `max_attempts` / `retry_after_cap_s` budget). Internal API.

## [0.5.1] — 2026-05-10

### Fixed

- **`PageChunker` now actually splits multi-page documents.** The
  Docling adapter's `get_markdown()` produced markdown with no page
  markers, so `clichefactory.chunking.PageChunker` always fell back
  to `TokenChunker` and emitted a single chunk for any multi-page
  document under the token cap. `extract_long(..., chunker=PageChunker(
  pages_per_chunk=N))` therefore never exercised its merge path on
  small docs. The adapter now assembles per-page markdown via
  `build_per_page_markdown` and joins it with the canonical
  `<!-- cf:page N -->` markers that `PageChunker._PAGE_MARKER_PATTERNS`
  matches first. Both the default `output_mode="markdown"` path and
  the `output_mode="structured"` path emit markers; the structured
  path uses a new `pages_to_markdown` helper that walks the
  document-model `Page` sequence directly.

### Added

- `emit_page_marker(n)`, `assemble_paged_markdown(pages_md)`, and
  `pages_to_markdown(pages)` helpers in
  `clichefactory._engine.parsers.parser_utils.pdf.docling_helpers`.
  Internal API; surfaced for parsers that build their own markdown
  outside the Docling adapter and want PageChunker compatibility.

## [0.5.0] — 2026-05-10

### Removed

- **`environment` plumbing dropped from the SDK.** The
  `environment=` keyword argument on the deprecated
  `Client.with_scope()`, the `environment` field on the internal
  `Scope` dataclass, and the `"environment"` key on the canonical
  envelope `scope` and on the presign request body are all gone.
  The ClicheFactory backend treats `environment` as request metadata
  only — it has not driven bucket selection or any other routing for
  several releases — and the matching server-side request schemas
  declare it optional with a default, so omitting it is wire-compatible
  with the deployed service. No public caller in this codebase passed
  `environment` through any of these surfaces, so this is effectively
  a dead-code removal; the externally visible behavior is unchanged.

### Documentation

- Cleaned up internal-deployment naming in `README.md`, `RELEASE.md`,
  and source-code comments / docstrings. Replaced references to a
  specific internal backend service name with neutral phrasing
  ("the ClicheFactory service" / "the backend"). No code paths
  changed.
- Moved the post-publish "bump the floor in downstream consumers" step
  out of `RELEASE.md`. That step is operator-internal and lives in
  the local release runbook now; this file is purely "how to publish
  to PyPI".

## [0.4.2] — 2026-05-10

### Documentation

- Reframe the service-mode README to match the new default. The SDK has
  targeted `https://api.clichefactory.com` since 0.4.1, but the README
  still read like local dev was the happy path and `CLICHEFACTORY_API_URL`
  was something you set "for production". It's the other way around now:
  install, set `CLICHEFACTORY_API_KEY`, call `factory()` — same shape as
  the OpenAI / Anthropic SDKs. `CLICHEFACTORY_API_URL` is the override
  for local aio-server development and self-hosting.

## [0.4.1] — 2026-05-10

### Changed

- **Service-mode default base URL is now `https://api.clichefactory.com`**
  (was `http://127.0.0.1:4000`). The aio-server is live in production at
  this hostname, so installs of the SDK with no configuration now talk to
  the public API by default. Local development must set
  `CLICHEFACTORY_API_URL` (e.g. `http://localhost:4000`, or
  `http://aio-server:8000` inside the Docker dev network) to point the
  SDK back at a local instance. The explicit `Cliche(base_url=...)` /
  CLI `--base-url` overrides and `~/.clichefactory/config.toml`
  precedence are unchanged.

## [0.4.0] — 2026-05-09

### Added

- **Fast mode now works for every format we have a parser for.** The
  `mode="fast"` / `mode="one-shot"` extract path used to send raw bytes
  directly to the LLM and would fail with a vendor `400 INVALID_ARGUMENT`
  when the MIME was not supported (e.g. `message/rfc822` for emails,
  Office formats, CSV). The SDK now pre-flights via the new
  `AIClient.supports_bytes(mime)` capability check and, when the vendor
  cannot accept the bytes directly, transparently parses the file to
  markdown locally and runs a single
  `client.extract(text=markdown, schema=...)` call. Fast-mode semantics
  are preserved (one LLM call for the extraction itself, no DSPy
  pipeline). PDFs and common image MIMEs (`image/jpeg|png|gif|webp`)
  continue to use the multimodal raw-bytes path unchanged.
- **`AIClient.supports_bytes(mime)`** added to the protocol. Each
  built-in client (`GeminiAIClient`, `OpenAIAIClient`,
  `AnthropicAIClient`, `OllamaAIClient`) implements it. Ollama always
  returns `False` (no multimodal support in MVP).
- **`UnsupportedBytesMimeError`** raised by `extract_from_bytes` when
  callers bypass the capability check and pass an unsupported MIME.
  Replaces the cryptic raw vendor `400` for that case.
- **`is_default_direct_bytes_mime` / `client_supports_bytes`** helper
  functions exported from `clichefactory._engine.ai_clients` for callers
  building their own routing (e.g. `aio-server` extraction service). The
  free `client_supports_bytes(client, mime)` falls back to a conservative
  default (PDF + common image MIMEs) when a BYO client does not
  implement `supports_bytes`.

### Notes for consumers

- No public `Cliche.extract` argument changed. Existing callers running
  `mode="fast"` on EML / DOCX / XLSX / CSV / ODT / DOC will start
  succeeding instead of raising. Latency increases by the local parse
  step (typically <300 ms for emails and small office docs); LLM call
  count is unchanged.
- BYO `AIClient` implementations that do not declare `supports_bytes`
  keep working — the SDK falls back to a default heuristic. Implementing
  `supports_bytes` is recommended so vendor-specific MIME support can be
  declared explicitly.

## [0.3.0] — 2026-05-01

### Added

- **Automatic retries on transient service errors.** Service-mode HTTP
  callsites (`extract`, `to_markdown`, presigned upload, presigned PUT)
  now retry on connection / read errors and on `408`, `425`, `429`,
  `500`, `502`, `503`, `504` responses. Bounded at 4 attempts with
  full-jitter exponential backoff (max 8 s per sleep). When the server
  sends `Retry-After` (e.g. when rate-limited), the SDK honors it,
  clamped to 30 s so a misbehaving upstream can't park a request
  indefinitely. Non-retryable 4xx responses (auth, validation,
  not-found) still fail fast as before.
- **Idempotency keys on retries.** `extract` already derived an
  idempotency key from the request payload and sent it inside the
  canonical envelope; the same key is now reused on every retry so the
  server replays the cached response instead of double-billing. The
  `to_markdown` and presigned-upload requests now also derive a stable
  key and send it as the `Idempotency-Key` HTTP header. The presigned
  S3 PUT itself is naturally idempotent on URL+content, so no key is
  required there — retries just cover transport hiccups.

### Notes for consumers

- No public API changed. The retry / idempotency wiring is internal to
  the service-mode transport layer; existing call sites get the new
  behavior automatically on upgrade.
- Users wanting to pin their own idempotency key (today the SDK derives
  one from the request body) — that knob is still deferred until a real
  trigger surfaces.

## [0.2.2] — 2026-04-29

### Fixed
- **OpenAI client**: switched from `max_tokens` to `max_completion_tokens` for
  compatibility with newer OpenAI models (GPT-5.x, o-series) that reject the
  legacy parameter. Reasoning models (o1/o3/o4 prefixes) now also have
  `temperature` omitted, since they reject it.
- **Anthropic client**: structured output schemas now have
  `additionalProperties: false` recursively applied to all object nodes,
  required by the Anthropic Messages API for `json_schema` outputs.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(pre-1.0: minor bumps may introduce additive public API, patch bumps are
bugfix/docs only).

## [0.2.0] — 2026-04-19

Long-document extraction: chunk a document, extract per chunk, merge results
into a single Pydantic model. Purely additive; no changes to existing APIs.

### Added

- **`Cliche.extract_long` / `extract_long_async`** — new top-level entry point
  for documents that exceed the single-call LLM context window (typically
  longer than ~20 pages). Runs `to_markdown` once, chunks the markdown,
  extracts each chunk in parallel via the existing `extract(text=...)` path,
  and merges per-field using a configurable resolver.
- **`clichefactory.chunking`** — public chunking strategies:
  - `TokenChunker` (default) — token-budgeted splits with configurable overlap.
  - `PageChunker` — splits on markdown page markers; falls back to
    `TokenChunker` when the document has no detectable page breaks (emits a
    warning so the fallback is visible).
  - `HeadingChunker` — splits on markdown headings, re-chunking oversize
    sections with `TokenChunker`.
  - `ChunkStrategy` protocol for custom chunkers.
- **`clichefactory.resolvers`** — built-in per-field merge strategies:
  - Scalar: `first_non_null`, `last_non_null`, `most_common`,
    `pick_by_confidence`.
  - Numeric: `sum_numeric`, `max_numeric`, `min_numeric`.
  - Collection: `concat`, `concat_dedupe`, `union_by`.
  - `llm_reconcile` — v1 stub; currently falls back to `most_common`, full
    LLM-driven reconciliation planned for a subsequent release.
  - String aliases (`"first_non_null"`, `"concat_dedupe"`,
    `"concat_dedupe_by=invoice_number"`, …) for config-driven setups.
- **`resolvers=` keyword** on `Client.cliche()` and `Cliche(...)` — mirrors
  the existing `postprocess` hook, so per-field merge rules can be set
  once at the cliche level and overridden per `extract_long` call.
- **Default resolver policy** — driven by the target Pydantic model's JSON
  schema: arrays → `concat` with a **loud warning** recommending
  `concat_dedupe` or `concat_dedupe_by=<attr>`; scalars / objects →
  `first_non_null`.
- **New public types**: `Chunk`, `FieldValue`, `ResolverContext`,
  `Resolver`, `ResolverFn`, `ResolverSpec`, `ResolutionTrace`,
  `LongExtractionResult` (returned when `include_chunk_results=True`,
  exposing per-chunk results, per-field values, resolution traces,
  warnings and aggregated cost).
- **New exception**: `LongExtractionError` with a code taxonomy:
  `long.chunker_failed`, `long.no_chunks`, `long.all_chunks_failed`,
  `long.resolver_failed`, `long.unsupported_mode`,
  `long.unknown_resolver`, `long.invalid_resolver`.
- **README**: new "Long documents (chunk + merge)" section with usage,
  chunker and resolver tables, default-policy explanation, and the debug
  surface of `LongExtractionResult`.
- **Tests**: 52 new unit tests covering resolvers, chunkers, default policy,
  and end-to-end orchestration with mocked `to_markdown` / `extract`.

### Limitations (v1)

- `extract_long` only runs the BYOK one-shot `extract(text=...)` path per
  chunk. `mode="trained" | "robust" | "robust-trained"` and `artifact_id=`
  are explicitly rejected with `LongExtractionError("long.unsupported_mode")`
  until we add per-chunk support for them.
- `llm_reconcile` is a stub (see above).
- No server-side `extraction_mode="long"` yet — this release is SDK-only.
  A server implementation will be considered once Emio UI demand validates
  the resolver patterns.

## [0.1.0] — 2026-04-12

- Initial public release.
