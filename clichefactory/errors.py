from __future__ import annotations

from dataclasses import dataclass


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


class TrainingError(ClicheFactoryError):
    pass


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

