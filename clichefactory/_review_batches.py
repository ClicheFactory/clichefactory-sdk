"""Review batches and training from them: the four public routes, and waiting for a run.

- ``POST /v1/review-batches`` and ``GET /v1/review-batches/{batch_id}``
- ``POST /v1/review-batches/{batch_id}/training`` and
  ``GET /v1/review-batches/{batch_id}/training/{training_id}``

Unlike drafts and presigns, the two starts do not derive their
``Idempotency-Key`` from the request body. A batch that failed for want of
credits, or a run that failed, is started again with the same body, and the
service replays whatever an old key started (Emio keeps a derived key past the
24 hours), so the same body must be free to start something new. The training
body also holds the model key. So each call gets a fresh UUID, reused for the
SDK's own retries of that call; a caller who retries across processes passes
their own.

The model key (``llm.api_key``) is a ``SecretStr`` until the request is sent,
and nothing here puts the request body in an error, a hint or a log line. The
service never echoes it either.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import httpx
from pydantic import ValidationError as PydanticValidationError

from clichefactory._retry import is_in_flight_conflict, request_with_retries
from clichefactory._service_url import resolve_service_base_url
from clichefactory.errors import (
    AlreadyInFlightError,
    AuthenticationError,
    ErrorInfo,
    NotEnoughReviewedError,
    NotFoundError,
    ReviewBatchError,
    ServiceUnavailableError,
    TrainingError,
    TrainingInProgressError,
    ValidationError,
)
from clichefactory.types import Endpoint, Training, TrainingModel

MAX_FILES = 100
_CREATE_TIMEOUT_S = 300.0  # the service copies every document before it answers
_READ_TIMEOUT_S = 30.0
_START_TIMEOUT_S = 60.0

# Patched by tests.
_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
_monotonic: Callable[[], float] = time.monotonic


def new_idempotency_key() -> str:
    return uuid.uuid4().hex


# ── Requests ─────────────────────────────────────────────────────────────


def _url(base_url: str | None, *parts: int | str) -> str:
    return resolve_service_base_url(base_url) + "/v1/review-batches" + "".join(f"/{p}" for p in parts)


async def _request(
    method: str,
    url: str,
    *,
    api_key: str,
    timeout: float,
    body: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    final: Callable[[httpx.Response], bool] | None = None,
) -> httpx.Response:
    headers = {"X-API-KEY": api_key}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:

            async def _send() -> httpx.Response:
                return await client.request(method, url, json=body, headers=headers)

            return await request_with_retries(_send, final=final)
    except httpx.RequestError as e:
        raise ServiceUnavailableError(
            ErrorInfo(
                code="service.unavailable",
                message="Could not reach ClicheFactory service.",
                hint=f"{type(e).__name__}: {e}",
                retryable=True,
            )
        ) from e


def _json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return None


def _detail(resp: httpx.Response) -> Any:
    body = _json(resp)
    return body.get("detail") if isinstance(body, dict) else None


def _message(detail: Any, default: str) -> str:
    """The service's reason: a string, ``{message}``, or the nested 403 ``{detail}``."""
    if isinstance(detail, str) and detail.strip():
        return detail
    if isinstance(detail, dict):
        for key in ("message", "detail"):
            if isinstance(detail.get(key), str) and detail[key].strip():
                return detail[key]
    return default


def _body_problems(detail: list[Any]) -> str:
    """A 422 list as ``field: problem``; the service never quotes a value, and neither do we."""
    out = []
    for item in detail:
        if not isinstance(item, dict):
            continue
        loc = ".".join(str(p) for p in item.get("loc") or () if p != "body")
        out.append(f"{loc}: {item.get('msg')}" if loc else str(item.get("msg")))
    return "; ".join(out) or "the request body is invalid"


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers["Retry-After"])
    except (KeyError, ValueError):
        return None


def _account_busy(resp: httpx.Response) -> bool:
    """The training start's 429 "your account already has a run": ``detail`` is an object.

    The rate limiter's 429 has a string ``detail`` and is retried as usual.
    """
    return resp.status_code == 429 and isinstance(_detail(resp), dict)


def _raise_for(resp: httpx.Response, *, what: str) -> None:
    """Map a refusal of a review-batch route to a typed error. ``what``: ``review_batch`` or ``training``."""
    status = resp.status_code
    if 200 <= status < 300:
        return
    detail = _detail(resp)
    refused = ReviewBatchError if what == "review_batch" else TrainingError

    if status == 401:
        raise AuthenticationError(
            ErrorInfo(code="auth.invalid_api_key", message="Invalid API key for service.")
        )
    if status == 403:
        # The balance pre-check answers {"detail": {"detail": "...", ...}}.
        credits = isinstance(detail, dict)
        raise refused(
            ErrorInfo(
                code=f"{what}.insufficient_credits" if credits else f"{what}.forbidden",
                message=_message(detail, "The service refused the request (HTTP 403)."),
                hint=(
                    "See the balance with client.balance() or `clichefactory balance`; "
                    "top up in the web app."
                    if credits
                    else None
                ),
            )
        )
    if status == 404:
        message = _message(detail, "Not found.")
        if what == "review_batch" and "file_uri" in message:
            code = "review_batch.file_not_found"
        else:
            code = f"{what}.not_found"
        raise NotFoundError(ErrorInfo(code=code, message=message))
    if is_in_flight_conflict(resp):
        raise AlreadyInFlightError(
            ErrorInfo(
                code="service.already_in_flight",
                message="The same request (same Idempotency-Key) is still being processed.",
                hint=(
                    f"Retry in ~{resp.headers.get('Retry-After', '?')}s with the same "
                    "idempotency_key; the service will answer with what it started."
                ),
                retryable=True,
            )
        )
    if status in (409, 429) and isinstance(detail, dict) and what == "training":
        busy_account = status == 429
        raise TrainingInProgressError(
            ErrorInfo(
                code="training.account_busy" if busy_account else "training.batch_busy",
                message=_message(detail, "A training run is already going."),
                hint=(
                    "Your account already has an API-started run: start this one when it "
                    "has finished. Read that run with client.training(batch_id, training_id)."
                    if busy_account
                    else "Read that run with client.training(batch_id, e.training_id)."
                ),
            ),
            training_id=detail.get("training_id"),
            retry_after=_retry_after(resp) if busy_account else None,
        )
    if status == 422:
        if isinstance(detail, dict) and "required" in detail:
            raise NotEnoughReviewedError(
                ErrorInfo(
                    code="training.too_few_reviewed",
                    message=_message(detail, "Too few documents are reviewed to train."),
                    hint=(
                        "Ask the reviewer to finish more documents: only 'Save and complete' "
                        "counts. See items.reviewed in client.review_batch(batch_id)."
                    ),
                ),
                reviewed=detail.get("reviewed"),
                required=detail.get("required"),
            )
        message = (
            _body_problems(detail)
            if isinstance(detail, list)
            else _message(detail, "The service rejected the request (HTTP 422).")
        )
        raise ValidationError(ErrorInfo(code=f"{what}.invalid_request", message=message))
    if status == 429:
        raise ServiceUnavailableError(
            ErrorInfo(
                code="service.rate_limited",
                message="Rate limited by the service.",
                hint=f"Retry after {resp.headers.get('Retry-After', 'a few')} seconds.",
                retryable=True,
            )
        )
    if status in (400, 415):
        raise refused(
            ErrorInfo(
                code=f"{what}.rejected",
                message=_message(detail, f"The service rejected the request (HTTP {status})."),
            )
        )
    if status == 503:
        raise ServiceUnavailableError(
            ErrorInfo(
                code=f"{what}.unavailable",
                message=_message(detail, "Review batches are not available on this server."),
                retryable=True,
            )
        )
    raise ServiceUnavailableError(
        ErrorInfo(
            code=f"service.{what}_failed",
            message=f"The service could not answer (HTTP {status}).",
            hint=resp.text[:2000],
            retryable=status >= 500,
        )
    )


def _answer(resp: httpx.Response, *, what: str, required: tuple[str, ...]) -> dict[str, Any]:
    _raise_for(resp, what=what)
    data = _json(resp)
    if not isinstance(data, dict) or any(k not in data for k in required):
        raise ServiceUnavailableError(
            ErrorInfo(
                code="service.invalid_response",
                message="Service returned an unexpected response.",
                hint=str(data)[:2000],
            )
        )
    return data


# ── The four routes ──────────────────────────────────────────────────────


async def service_create_review_batch(
    *, base_url: str | None, api_key: str, body: dict[str, Any], idempotency_key: str
) -> dict[str, Any]:
    """``POST /v1/review-batches`` with ``file_uris``: ``{batch_id, review_url, status}``."""
    resp = await _request(
        "POST",
        _url(base_url),
        api_key=api_key,
        timeout=_CREATE_TIMEOUT_S,
        body=body,
        idempotency_key=idempotency_key,
    )
    return _answer(resp, what="review_batch", required=("batch_id", "review_url", "status"))


async def service_get_review_batch(*, base_url: str | None, api_key: str, batch_id: int) -> dict[str, Any]:
    """``GET /v1/review-batches/{batch_id}``."""
    resp = await _request("GET", _url(base_url, batch_id), api_key=api_key, timeout=_READ_TIMEOUT_S)
    return _answer(resp, what="review_batch", required=("batch_id", "review_url", "status"))


async def service_start_training(
    *,
    base_url: str | None,
    api_key: str,
    batch_id: int,
    llm: TrainingModel | None,
    idempotency_key: str,
) -> dict[str, Any]:
    """``POST /v1/review-batches/{batch_id}/training``: ``{training_id, status}``."""
    body: dict[str, Any] = {}
    if llm is not None:
        body["llm"] = {
            "provider_model": llm.provider_model,
            "api_key": llm.api_key.get_secret_value(),
            **{k: v for k in ("max_tokens", "temperature") if (v := getattr(llm, k)) is not None},
        }
    resp = await _request(
        "POST",
        _url(base_url, batch_id, "training"),
        api_key=api_key,
        timeout=_START_TIMEOUT_S,
        body=body,
        idempotency_key=idempotency_key,
        final=_account_busy,
    )
    return _answer(resp, what="training", required=("training_id", "status"))


async def service_get_training(
    *, base_url: str | None, api_key: str, batch_id: int, training_id: int
) -> dict[str, Any]:
    """``GET /v1/review-batches/{batch_id}/training/{training_id}``."""
    resp = await _request(
        "GET", _url(base_url, batch_id, "training", training_id), api_key=api_key, timeout=_READ_TIMEOUT_S
    )
    return _answer(resp, what="training", required=("training_id", "status"))


# ── Arguments ────────────────────────────────────────────────────────────


def check_id(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValidationError(
            ErrorInfo(code="input.invalid_id", message=f"{name} must be a positive integer, got {type(value).__name__}.")
        )
    return value


def training_model(llm: TrainingModel | Endpoint | Mapping[str, Any] | None) -> TrainingModel | None:
    """``llm=`` as a :class:`TrainingModel`, refusing it without quoting any value."""
    if llm is None or isinstance(llm, TrainingModel):
        return llm
    if isinstance(llm, Endpoint):
        extra = [k for k in ("num_retries", "api_base") if getattr(llm, k) is not None]
        if extra:
            raise ValidationError(
                ErrorInfo(
                    code="training.invalid_llm",
                    message=f"Training does not take {', '.join(extra)}.",
                    hint="Pass provider_model, api_key and optionally max_tokens and temperature.",
                )
            )
        llm = llm.model_dump(include={"provider_model", "api_key", "max_tokens", "temperature"}, exclude_none=True)
    if not isinstance(llm, Mapping):
        raise ValidationError(
            ErrorInfo(
                code="training.invalid_llm",
                message=f"llm must be a TrainingModel, an Endpoint or a dict, not {type(llm).__name__}.",
            )
        )
    try:
        return TrainingModel.model_validate(dict(llm))
    except PydanticValidationError as e:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
            for err in e.errors(include_input=False, include_url=False, include_context=False)
        )
        raise ValidationError(
            ErrorInfo(
                code="training.invalid_llm",
                message=f"Invalid llm: {problems}.",
                hint='e.g. {"provider_model": "openai/gpt-4o-mini", "api_key": ...}',
            )
        ) from None


# ── Waiting for a run ────────────────────────────────────────────────────


async def wait_for_training(
    read: Callable[[], Awaitable[Training]],
    *,
    poll_interval: float,
    timeout: float | None,
    publish_timeout: float,
) -> Training:
    """Read the run until it is done: failed, or succeeded with a ``config_id``.

    A run that succeeded but whose config is not published yet reads
    ``succeeded`` with ``config_id`` null and ``error`` set; each read retries
    the publish (at most every 2 minutes), so keep reading for up to
    ``publish_timeout`` seconds before giving up.
    """
    if poll_interval <= 0:
        raise ValidationError(ErrorInfo(code="input.invalid_poll_interval", message="poll_interval must be > 0."))
    started = _monotonic()
    succeeded_at: float | None = None
    while True:
        run = await read()
        now = _monotonic()
        if run.status == "failed":
            raise TrainingError(
                ErrorInfo(
                    code="training.failed",
                    message=run.error or "The training run failed.",
                    hint="Fix the cause, then start again: client.start_training() uses a new Idempotency-Key.",
                ),
                training=run,
            )
        if run.status == "succeeded":
            if run.config_id:
                return run
            succeeded_at = now if succeeded_at is None else succeeded_at
            if now - succeeded_at >= publish_timeout:
                raise TrainingError(
                    ErrorInfo(
                        code="training.not_published",
                        message=(
                            "The run succeeded, but its config could not be published yet"
                            + (f": {run.error}" if run.error else ".")
                        ),
                        hint="Read the run again later with client.training(); each read retries the publish.",
                        retryable=True,
                    ),
                    training=run,
                )
        delay = poll_interval
        if timeout is not None:
            left = timeout - (now - started)
            if left <= 0:
                raise TrainingError(
                    ErrorInfo(
                        code="training.wait_timeout",
                        message=f"Stopped waiting after {timeout:g}s; the run is {run.status}.",
                        hint="The run goes on. Wait again, or read it with client.training().",
                        retryable=True,
                    ),
                    training=run,
                )
            delay = min(delay, left)
        await _sleep(delay)
