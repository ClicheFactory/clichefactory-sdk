from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ErrorInfo:
    code: str
    message: str
    hint: str | None = None
    request_id: str | None = None
    retryable: bool | None = None


class ClicheFactoryError(Exception):
    """Base exception for the public `clichefactory` SDK."""

    def __init__(self, info: ErrorInfo):
        super().__init__(info.message)
        self.info = info


class ConfigurationError(ClicheFactoryError):
    pass


class AuthenticationError(ClicheFactoryError):
    pass


class ServiceUnavailableError(ClicheFactoryError):
    pass


class AlreadyInFlightError(ClicheFactoryError):
    """Raised when an identical request is still being processed server-side.

    The ClicheFactory service deduplicates requests by
    ``(tenant_id, idempotency_key, endpoint)`` and returns HTTP 409 with a
    ``Retry-After`` header while the original attempt is in flight. The
    SDK polls these 409s automatically for a bounded number of attempts;
    when polling is exhausted but the server is still working, callers
    see this typed error instead of a generic ``ParsingError`` /
    ``ExtractionError`` / ``UploadError``.

    The retry is *safe*: the SDK derives the idempotency key
    deterministically from the request body, so re-running the same call
    later will either hit the server's cached response (byte-identical
    replay) or take over once the original attempt completes.

    Error codes:

    - ``service.already_in_flight`` — a previous attempt with the same
      payload is still running on the service.
    """

    pass


class NotFoundError(ClicheFactoryError):
    """Raised when the service has no such resource for this API key.

    Error codes:

    - ``config.not_found`` — ``client.config(config_id)`` found no published
      config with that ID in the API key's account. An unknown ID, a revoked
      config and another account's config all raise this, on purpose.
    - ``review_batch.not_found`` — no such review batch for this API key, or
      one made in the web app (only API-created batches are served).
    - ``review_batch.file_not_found`` — nothing was uploaded to one of the
      ``file_uris`` (yet).
    - ``training.not_found`` — no such run on that batch for this API key.
    """

    pass


class UploadError(ClicheFactoryError):
    pass


class UnsupportedModeError(ClicheFactoryError):
    pass


class UnsupportedParserError(ClicheFactoryError):
    pass


class ParsingError(ClicheFactoryError):
    pass


class ExtractionError(ClicheFactoryError):
    pass


class ReviewBatchError(ClicheFactoryError):
    """Raised when the service refuses to create a review batch.

    Error codes:

    - ``review_batch.rejected`` — the request cannot be served (HTTP 400): an
      unknown ``config_id``, a schema or model that cannot be used, an empty
      or too large file. The message is the service's reason.
    - ``review_batch.insufficient_credits`` — the balance cannot cover one
      extraction page per document (see ``client.balance()``).
    - ``review_batch.forbidden`` — any other refusal (HTTP 403), e.g. an API
      key whose account has no workspace in the web app.
    """

    pass


class TrainingError(ClicheFactoryError):
    """Raised when training from a review batch is refused or ends without a config.

    ``training`` is the run as last read, when there is one.

    Error codes:

    - ``training.rejected`` — HTTP 400: no ``llm`` and the batch's config has no
      model key, or a provider training does not support.
    - ``training.insufficient_credits`` — a free account or no credits.
    - ``training.forbidden`` — any other refusal (HTTP 403).
    - ``training.failed`` — the run failed (``wait_for_training()``); the
      message is its ``error``. Fix the cause and start again.
    - ``training.not_published`` — the run succeeded but its config could not
      be published in time (``wait_for_training()``). Each read retries the
      publish, so read it again later.
    - ``training.wait_timeout`` — ``wait_for_training()`` stopped waiting; the
      run goes on.
    """

    def __init__(self, info: ErrorInfo, *, training: Any = None):
        super().__init__(info)
        self.training = training


class TrainingInProgressError(TrainingError):
    """Raised when a run is already going: wait for it rather than start another.

    ``training_id`` is that run (``client.training(batch_id, training_id)``).

    Error codes:

    - ``training.batch_busy`` — the batch is already training (HTTP 409).
    - ``training.account_busy`` — the account already has an API-started run
      (HTTP 429). ``retry_after`` is the service's suggested wait in seconds;
      start this one when the other has finished. The SDK does not retry it.
    """

    def __init__(
        self,
        info: ErrorInfo,
        *,
        training_id: int | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(info)
        self.training_id = training_id
        self.retry_after = retry_after


class NotEnoughReviewedError(TrainingError):
    """Raised when too few documents are reviewed to train (HTTP 422).

    ``reviewed`` documents are saved as complete; training needs ``required``
    (10). Ask the reviewer to finish more: only **Save and complete** counts.

    Error codes:

    - ``training.too_few_reviewed``
    """

    def __init__(self, info: ErrorInfo, *, reviewed: int | None = None, required: int | None = None):
        super().__init__(info)
        self.reviewed = reviewed
        self.required = required


class ValidationError(ClicheFactoryError):
    pass


class ModelDraftError(ClicheFactoryError):
    """Raised when ``client.draft_model()`` gets no draft back.

    Error codes:

    - ``draft.invalid`` — the description could not be turned into a valid
      schema. Not billed. The hint lists the problems; describe the fields
      more concretely, or split a long request into smaller ones.
    - ``draft.insufficient_credits`` — the balance is too low for a draft
      (see ``client.balance()``).
    - ``draft.rejected`` — the service rejected the request (HTTP 4xx), for
      example a description over 4000 characters; the hint has its reason.
    """

    pass


class LongExtractionError(ClicheFactoryError):
    """Raised when long-document orchestration fails.

    Error codes:

    - ``long.chunker_failed`` — the ``ChunkStrategy`` raised while splitting.
    - ``long.no_chunks`` — the chunker produced zero chunks.
    - ``long.all_chunks_failed`` — every per-chunk extraction raised.
    - ``long.resolver_failed`` — a resolver callable raised while merging.
    - ``long.unsupported_mode`` — requested mode can't run per-chunk today.
    """

    pass

