from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, SecretStr

PostprocessFn = Callable[[dict[str, Any]], dict[str, Any]]
"""Type alias for a user-supplied postprocessing hook.

A ``PostprocessFn`` is called on the raw extraction result dict *after* the
built-in numeric coercion and *before* Pydantic validation::

    raw LLM dict → [system coerce] → [PostprocessFn] → Pydantic validate

The function receives and must return a ``dict[str, Any]``.  It can modify
values in-place or return a new dict.

Example::

    def normalise_dates(result: dict) -> dict:
        if "invoice_date" in result:
            result["invoice_date"] = parse_date(result["invoice_date"])
        return result

    cliche = client.cliche(Invoice, postprocess=normalise_dates)
"""


@dataclass(frozen=True, slots=True)
class PartialExtraction:
    """Extraction payload when the model output did not fully match the schema.

    Returned when ``allow_partial=True`` and validation failed server-side or
    locally; ``raw`` holds the coerced/postprocessed dict, and
    ``validation_errors`` is the Pydantic error list.
    """

    raw: dict[str, Any]
    validation_errors: list[dict[str, Any]]


class Endpoint(BaseModel):
    """BYOK endpoint configuration (maps to server ModelEndpointPayload)."""

    model_config = ConfigDict(extra="forbid")

    provider_model: str | None = None
    # Kept out of repr(), so printing a client's model never shows the key.
    api_key: str | None = Field(default=None, repr=False)
    max_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    num_retries: int | None = Field(default=None, ge=0)
    api_base: str | None = None


PdfImageParser = Literal["docling", "docling_vlm", "ocr_llm", "vision_layout"]
PdfOcrEngine = Literal["tesseract", "rapidocr", "easyocr"]
ImageParser = Literal["pytesseract", "rapidocr", "docling", "ocr_llm"]


class ParsingOptions(BaseModel):
    """Public parsing options. Mirrors `aio.config.AioConfig` / server ParsingPayload."""

    model_config = ConfigDict(extra="forbid")

    # PDF
    pdf_image_parser: PdfImageParser | None = None
    pdf_fallback_to_ocr_llm: bool | None = None
    pdf_structured_fallback_to_image: bool | None = None
    pdf_ocr_engine: PdfOcrEngine | None = None
    pdf_ocr_lang: str | None = None
    use_ocr_llm_body: bool | None = None

    # Images
    image_parser: ImageParser | None = None
    image_parser_fallback: bool | None = None
    image_parser_lang: str | None = None


class CostInfo(BaseModel):
    """SDK-facing cost payload (flexible, supports service + BYOK)."""

    model_config = ConfigDict(extra="allow")

    total_usd: float | None = None
    breakdown: dict[str, Any] | None = None


class ExtractionCost(BaseModel):
    """What one service-mode extraction cost.

    Returned with the result by ``extract(..., return_cost=True)``.
    ``credits_used`` is 0 when free pages covered the call.
    """

    model_config = ConfigDict(extra="allow")

    credits_used: int = 0
    pages: int = 0
    credits_per_page: int | None = None


class PagesAtRate(BaseModel):
    """What the balance buys at one per-page rate."""

    model_config = ConfigDict(extra="allow")

    credits_per_page: int
    pages: int | None = None  # None when the rate is 0 credits per page


class PagesRemaining(BaseModel):
    """The balance as pages: per extraction mode (fast, balanced, robust), and for to-markdown."""

    model_config = ConfigDict(extra="allow")

    extract: dict[str, PagesAtRate] = Field(default_factory=dict)
    extract_byok: dict[str, PagesAtRate] = Field(default_factory=dict)
    to_markdown: PagesAtRate | None = None
    to_markdown_byok: PagesAtRate | None = None


class Balance(BaseModel):
    """The credit balance of the account the API key belongs to (``client.balance()``)."""

    model_config = ConfigDict(extra="allow")

    tenant_id: str
    balance_credits: int = 0
    currency: str | None = None
    free_extraction_pages_remaining: int = 0
    low_balance_threshold_credits: int = 0
    pages_remaining: PagesRemaining | None = None


class Config(BaseModel):
    """A saved config of the API key's account (``client.configs()``).

    Pass ``config_id`` to ``extract(..., config_id=...)``. Never carries the
    model key: ``has_byok_key`` only says whether the config has one.
    """

    model_config = ConfigDict(extra="ignore")

    config_id: str
    tenant_id: str
    name: str
    extraction_mode: str | None = None  # None: the default; else "fast", "robust", "trained", ...
    has_schema: bool = False
    artifact_id: str | None = None
    model_name: str | None = None
    has_byok_key: bool = False
    max_tokens: int | None = None
    temperature: float | None = None
    allow_partial: bool | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ConfigDetail(Config):
    """One saved config with its schema (``client.config(config_id)``)."""

    # The JSON Schema the config extracts; None when it has none (a trained model brings its own).
    json_schema: dict[str, Any] | None = None


class ModelDraftNote(BaseModel):
    """One point for the user to review in a drafted schema."""

    model_config = ConfigDict(extra="ignore")

    field: str | None = None
    """``"Model.field"`` the note is about, or None for the schema as a whole."""
    kind: str
    """``assumption``, ``ambiguity``, ``unsupported`` or ``check``."""
    message: str


class ModelDraft(BaseModel):
    """A schema drafted from a plain-language description (``client.draft_model()``).

    ``json_schema`` goes to extraction unchanged, e.g.
    ``client.cliche(draft.json_schema).extract(file=...)``. Read ``notes``
    before a large batch: they say what the draft assumed and what it could
    not express. To change the draft, pass it back as ``current_model=``.
    """

    model_config = ConfigDict(extra="ignore")

    json_schema: dict[str, Any]
    """The schema, ready to extract with."""
    model: dict[str, Any]
    """The same schema in ClicheFactory's editor format; what refining sends back."""
    summary: str = ""
    notes: list[ModelDraftNote] = Field(default_factory=list)
    language: str = "en"
    """Language of ``summary`` and ``notes``."""
    credits_used: int = 0
    """0 when a free page paid for the draft."""


class ReviewBatchItems(BaseModel):
    """A review batch's documents, counted (``ReviewBatch.items``)."""

    model_config = ConfigDict(extra="ignore")

    total: int = 0
    prefilled: int = 0
    """Documents the prefill extracted values for."""
    failed: int = 0
    """Documents the prefill could not read; the reviewer can still fill them in."""
    reviewed: int = 0
    """Documents the reviewer saved as complete. Training needs at least 10."""
    corrected: int = 0
    """Reviewed documents where the reviewer changed a prefilled value."""


class ReviewBatch(BaseModel):
    """Sample documents, prefilled, for a person to review (``client.create_review_batch()``).

    ``status`` is ``"prefilling"``, ``"ready"`` (send ``review_url`` to the
    reviewer) or ``"failed"`` (``error`` says why). ``create_review_batch()``
    returns the ID, link and status only; ``client.review_batch(batch_id)``
    also has ``name``, ``items`` and ``created_at``.
    """

    model_config = ConfigDict(extra="ignore")

    batch_id: int
    status: str
    review_url: str
    """For the person who knows the documents: no account needed. Anyone with
    the link can review this batch, so share it only with them."""
    name: str | None = None
    error: str | None = None
    items: ReviewBatchItems | None = None
    created_at: datetime | None = None


class TrainingModel(BaseModel):
    """The model to train for and your key for it (``client.start_training(llm=...)``).

    ``provider_model`` is one ``"provider/name"`` string, e.g.
    ``"openai/gpt-4o-mini"``; training supports ``openai/``, ``anthropic/``
    and ``gemini/`` models. ``api_key`` is a ``SecretStr``: it never shows in a
    repr, a dump or a validation error.
    """

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    provider_model: str = Field(min_length=1, max_length=200)
    api_key: SecretStr = Field(min_length=1, max_length=300)
    max_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)


class TrainingProgress(BaseModel):
    """How far a run has got. For display: do not branch on ``phase`` or ``message``."""

    model_config = ConfigDict(extra="ignore")

    percent: float | None = None
    phase: str | None = None
    message: str | None = None


class TrainingScores(BaseModel):
    """Accuracy before and after training, from 0 to 1, on reviewed documents held out from it.

    With a small batch only a few documents are held out, so both are rough.
    """

    model_config = ConfigDict(extra="ignore")

    untrained: float | None = None
    trained: float | None = None


class Training(BaseModel):
    """A training run on a review batch (``client.start_training()``, ``client.training()``).

    ``status`` is ``"queued"``, ``"running"``, ``"succeeded"`` or ``"failed"``.
    The run is done when it has failed, or has succeeded **and** has a
    ``config_id``: publishing the trained config can lag the run, and ``error``
    says why while it does. ``client.wait_for_training()`` waits for that.
    """

    model_config = ConfigDict(extra="ignore")

    training_id: int
    batch_id: int
    status: str
    progress: TrainingProgress = Field(default_factory=TrainingProgress)
    error: str | None = None
    scores: TrainingScores = Field(default_factory=TrainingScores)
    config_id: str | None = None
    """The trained setup: pass it to ``extract(config_id=...)``."""
    created_at: datetime | None = None
    finished_at: datetime | None = None


class ExtractMeta(BaseModel):
    model_config = ConfigDict(extra="allow")

    request_id: str | None = None
    mode: str | None = None
    parser: str | None = None
    deployment: dict[str, Any] | None = None


class ExtractEnvelope(BaseModel):
    """Optional rich extract return envelope."""

    model_config = ConfigDict(extra="allow")

    data: dict[str, Any]
    costs: CostInfo | None = None
    document: dict[str, Any] | None = None
    meta: ExtractMeta | None = None


class TrainingMeta(BaseModel):
    model_config = ConfigDict(extra="allow")

    request_id: str | None = None


class TrainingMetrics(BaseModel):
    model_config = ConfigDict(extra="allow")

    baseline_score_on_dev: float | None = None
    final_score_on_dev: float | None = None
    final_score_full_dataset: float | None = None


class TrainingResultEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")

    job_id: str
    status: str
    metrics: TrainingMetrics | None = None
    costs: CostInfo | None = None
    meta: TrainingMeta | None = None


# ── Long-document extraction ─────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Chunk:
    """A slice of a long document's markdown.

    ``page_start`` / ``page_end`` are 1-indexed and inclusive.  They are
    ``None`` when the chunker cannot determine page boundaries (e.g. a
    plain text input, or markdown without page markers).
    """

    index: int
    text: str
    page_start: int | None = None
    page_end: int | None = None
    heading_path: tuple[str, ...] = ()
    char_start: int | None = None
    char_end: int | None = None


@dataclass(frozen=True, slots=True)
class FieldValue:
    """One field's value observed in one chunk's extraction result.

    ``value`` is ``None`` when the chunk produced no value for this field
    (missing, null, or an empty collection).  ``confidence`` is ``None``
    unless the underlying LLM provided logprobs/confidence data.
    """

    value: Any
    chunk: "Chunk"
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class ResolverContext:
    """Context passed to a resolver alongside the per-chunk values."""

    field_name: str
    field_schema: dict[str, Any]
    all_chunks: tuple["Chunk", ...]


# ``ResolverFn`` is the low-level callable contract.  A resolver can also
# be a string alias (e.g. ``"first_non_null"``) or a pre-built factory
# result from ``clichefactory.resolvers`` — see ``Resolver`` below.
ResolverFn = Callable[[list["FieldValue"], "ResolverContext"], Any]
Resolver = ResolverFn | str
ResolverSpec = dict[str, Resolver]


@dataclass(frozen=True, slots=True)
class ResolutionTrace:
    """Per-field record of which resolver ran and what it saw.

    Useful for debugging long-document merges and for review UIs.
    """

    field_name: str
    resolver_name: str
    per_chunk_values: tuple["FieldValue", ...]
    winning_chunk_indices: tuple[int, ...]
    final_value: Any
    warnings: tuple[str, ...] = ()


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class LongExtractionResult(Generic[T]):
    """Rich return type for ``Cliche.extract_long(include_chunk_results=True)``.

    When ``include_chunk_results=False`` (the default), ``extract_long`` returns
    just ``value`` directly so the signature matches ``extract``.
    """

    value: T
    chunks: tuple["Chunk", ...]
    per_chunk: tuple[Any, ...]
    per_field: dict[str, tuple["FieldValue", ...]]
    resolutions: dict[str, "ResolutionTrace"]
    warnings: tuple[str, ...] = ()
    cost: dict[str, Any] = field(default_factory=dict)

