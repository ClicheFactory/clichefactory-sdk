"""Review batches and training from them (#25): create, read, train, wait.

The payloads are the shapes FactoryServer serves (its ``tests/test_review_batches.py``
and ``tests/test_review_batch_training.py``).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from functools import partial

import httpx
import pytest
from pydantic import BaseModel

from clichefactory import (
    Endpoint,
    ModelDraft,
    NotEnoughReviewedError,
    NotFoundError,
    ReviewBatch,
    ReviewBatchError,
    Training,
    TrainingError,
    TrainingInProgressError,
    TrainingModel,
    factory,
)
from clichefactory import _retry, _review_batches
from clichefactory.errors import (
    AlreadyInFlightError,
    AuthenticationError,
    ConfigurationError,
    ServiceUnavailableError,
    ValidationError,
)

KEY = "sk-test-SECRET-model-key-1234"
CREATED = {"batch_id": 7, "review_url": "https://clichefactory.com/review/tok/", "status": "prefilling"}
STATUS = {
    "batch_id": 7,
    "name": "Invoices",
    "status": "ready",
    "error": None,
    "items": {"total": 3, "prefilled": 2, "failed": 1, "reviewed": 1, "corrected": 1},
    "review_url": "https://clichefactory.com/review/tok/",
    "created_at": "2026-12-01T10:00:00+00:00",
}
STARTED = {"training_id": 3, "status": "queued"}
RUN = {
    "training_id": 3,
    "batch_id": 7,
    "status": "succeeded",
    "progress": {"percent": 100.0, "phase": "done", "message": "Finished"},
    "error": None,
    "scores": {"untrained": 0.61, "trained": 0.88},
    "config_id": "cfg-trained",
    "created_at": "2026-12-05T10:00:00+00:00",
    "finished_at": "2026-12-05T10:40:00+00:00",
}
URIS = ["s3://bucket/t/api-input/a.pdf", "s3://bucket/t/api-input/b.pdf"]


class Invoice(BaseModel):
    number: str
    total: float


class Service:
    """A fake service: answers queued per ``(method, path)``, the last one repeated; records requests."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, str], list[httpx.Response]] = {}
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    def on(self, method: str, path: str, *answers: tuple) -> None:
        self.answers[(method, path)] = [
            httpx.Response(a[0], json=a[1], headers=a[2] if len(a) > 2 else None) for a in answers
        ]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/v1/uploads/presign":
            name = json.loads(request.content)["filename"]
            return httpx.Response(
                200,
                json={"upload_url": f"https://storage.test/{name}?sig=x", "file_uri": f"s3://bucket/t/{name}"},
            )
        if request.method == "PUT":
            return httpx.Response(200)
        queue = self.answers[(request.method, request.url.path)]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def sent(self, method: str, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.method == method and r.url.path == path]


@pytest.fixture
def service(monkeypatch) -> Service:
    svc = Service()
    real = httpx.AsyncClient
    monkeypatch.setattr(
        "clichefactory._review_batches.httpx.AsyncClient",
        partial(real, transport=httpx.MockTransport(svc.handler)),
    )

    async def fake_sleep(seconds: float) -> None:
        svc.sleeps.append(seconds)

    monkeypatch.setattr(
        _review_batches, "request_with_retries", partial(_retry.request_with_retries, sleep=fake_sleep)
    )
    return svc


def _client():
    return factory(mode="service", api_key="cf-key", base_url="http://svc.test")


def _body(request: httpx.Request) -> dict:
    return json.loads(request.content)


# ---------- create_review_batch() ----------


def test_create_with_file_uris_and_a_pydantic_schema(service):
    service.on("POST", "/v1/review-batches", (202, CREATED))
    batch = _client().create_review_batch(file_uris=URIS, schema=Invoice, name="Invoices")

    assert isinstance(batch, ReviewBatch)
    assert (batch.batch_id, batch.status, batch.review_url) == (7, "prefilling", CREATED["review_url"])
    assert batch.items is None  # only the read counts them
    (req,) = service.sent("POST", "/v1/review-batches")
    assert _body(req) == {"file_uris": URIS, "json_schema": Invoice.model_json_schema(), "name": "Invoices"}
    assert req.headers["X-API-KEY"] == "cf-key"
    assert re.fullmatch(r"[0-9a-f]{32}", req.headers["Idempotency-Key"])


def test_create_uploads_local_files_and_sends_their_uris(service, tmp_path):
    service.on("POST", "/v1/review-batches", (202, CREATED))
    paths = []
    for name in ("one.pdf", "two.pdf", "three.pdf"):
        (tmp_path / name).write_bytes(name.encode())
        paths.append(tmp_path / name)

    _client().create_review_batch(paths, config_id=" cfg-8e42 ")

    assert len(service.sent("POST", "/v1/uploads/presign")) == 3
    assert len([r for r in service.requests if r.method == "PUT"]) == 3
    (req,) = service.sent("POST", "/v1/review-batches")
    assert _body(req) == {
        "file_uris": ["s3://bucket/t/one.pdf", "s3://bucket/t/two.pdf", "s3://bucket/t/three.pdf"],
        "config_id": "cfg-8e42",
    }


def test_create_with_a_drafted_model(service):
    service.on("POST", "/v1/review-batches", (202, CREATED))
    draft = ModelDraft(json_schema={"type": "object"}, model={"name": "Invoice", "fields": []})
    _client().create_review_batch(file_uris=URIS, model=draft)
    (req,) = service.sent("POST", "/v1/review-batches")
    assert _body(req)["model"] == draft.model
    assert "json_schema" not in _body(req)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"file_uris": URIS}, "exactly one of schema, model and config_id"),
        ({"file_uris": URIS, "schema": Invoice, "config_id": "cfg-1"}, "exactly one of"),
        ({"schema": Invoice}, "files (local paths) or as file_uris"),
        ({"file_uris": [], "schema": Invoice}, "files (local paths) or as file_uris"),
        ({"files": ["a.pdf"], "file_uris": URIS, "schema": Invoice}, "not both"),
        ({"file_uris": URIS * 51, "schema": Invoice}, "at most 100"),
        ({"files": ["s3://bucket/a.pdf"], "schema": Invoice}, "pass uploaded documents as file_uris"),
        ({"file_uris": URIS, "schema": "Invoice"}, "Pydantic model class or a JSON Schema dict"),
        ({"file_uris": URIS, "config_id": "  "}, "non-empty"),
    ],
)
def test_create_refuses_bad_arguments_before_sending(service, kwargs, message):
    with pytest.raises(ValidationError, match=re.escape(message)):
        _client().create_review_batch(**kwargs)
    assert service.requests == []


def test_each_create_gets_its_own_key_and_retries_reuse_it(service):
    service.on("POST", "/v1/review-batches", (502, {"detail": "Bad gateway"}), (202, CREATED))
    client = _client()
    client.create_review_batch(file_uris=URIS, schema=Invoice)
    first, retry = service.sent("POST", "/v1/review-batches")
    assert first.headers["Idempotency-Key"] == retry.headers["Idempotency-Key"]

    client.create_review_batch(file_uris=URIS, schema=Invoice)
    assert service.sent("POST", "/v1/review-batches")[-1].headers["Idempotency-Key"] != first.headers[
        "Idempotency-Key"
    ]


def test_create_sends_a_given_idempotency_key(service):
    service.on("POST", "/v1/review-batches", (202, CREATED))
    _client().create_review_batch(file_uris=URIS, schema=Invoice, idempotency_key="batch-2026-12")
    assert service.requests[0].headers["Idempotency-Key"] == "batch-2026-12"


@pytest.mark.parametrize(
    "status, detail, error, code",
    [
        (403, {"detail": "Insufficient credit balance", "balance": 0}, ReviewBatchError, "review_batch.insufficient_credits"),
        (403, "A file_uri outside your account's storage.", ReviewBatchError, "review_batch.forbidden"),
        (400, "Config not found: cfg-x", ReviewBatchError, "review_batch.rejected"),
        (404, "Nothing was uploaded to file_uri s3://b/a.pdf (yet).", NotFoundError, "review_batch.file_not_found"),
        (422, "Idempotency-Key reused for a different request.", ValidationError, "review_batch.invalid_request"),
        (503, "Review batches are not available on this server.", ServiceUnavailableError, "review_batch.unavailable"),
        (401, "Invalid API key", AuthenticationError, "auth.invalid_api_key"),
    ],
)
def test_create_refusals_map_to_typed_errors(service, status, detail, error, code):
    service.on("POST", "/v1/review-batches", (status, {"detail": detail}))
    with pytest.raises(error) as e:
        _client().create_review_batch(file_uris=URIS, schema=Invoice)
    assert e.value.info.code == code
    if code != "auth.invalid_api_key":
        assert e.value.info.message == (detail["detail"] if isinstance(detail, dict) else detail)


def test_create_unexpected_answer(service):
    service.on("POST", "/v1/review-batches", (202, {"batch_id": 7}))
    with pytest.raises(ServiceUnavailableError, match="unexpected response"):
        _client().create_review_batch(file_uris=URIS, schema=Invoice)


def test_create_async(service):
    service.on("POST", "/v1/review-batches", (202, CREATED))
    batch = asyncio.run(_client().create_review_batch_async(file_uris=URIS, schema={"type": "object"}))
    assert batch.batch_id == 7


def test_review_batches_need_service_mode():
    client = factory(mode="local")
    with pytest.raises(ConfigurationError, match="service"):
        client.create_review_batch(file_uris=URIS, schema=Invoice)
    with pytest.raises(ConfigurationError, match="service"):
        client.review_batch(7)
    with pytest.raises(ConfigurationError, match="service"):
        client.start_training(7)


# ---------- review_batch() ----------


def test_review_batch_reads_status_and_counts(service):
    service.on("GET", "/v1/review-batches/7", (200, STATUS))
    batch = _client().review_batch(7)
    assert (batch.status, batch.name, batch.items.reviewed, batch.items.failed) == ("ready", "Invoices", 1, 1)
    assert batch.created_at.year == 2026


def test_review_batch_not_found(service):
    service.on("GET", "/v1/review-batches/8", (404, {"detail": "No such batch for this API key."}))
    with pytest.raises(NotFoundError) as e:
        _client().review_batch(8)
    assert e.value.info.code == "review_batch.not_found"


@pytest.mark.parametrize("bad", ["7", 0, -1, True, 7.0, None])
def test_ids_must_be_positive_integers(service, bad):
    with pytest.raises(ValidationError, match="batch_id must be a positive integer"):
        _client().review_batch(bad)
    with pytest.raises(ValidationError, match="training_id must be a positive integer"):
        _client().training(7, bad)
    assert service.requests == []


# ---------- start_training() ----------

TRAIN = "/v1/review-batches/7/training"


def test_start_training_sends_the_model_and_key(service):
    service.on("POST", TRAIN, (202, STARTED))
    run = _client().start_training(7, llm={"provider_model": "openai/gpt-4o-mini", "api_key": KEY, "temperature": 0.3})

    assert isinstance(run, Training)
    assert (run.training_id, run.batch_id, run.status, run.config_id) == (3, 7, "queued", None)
    (req,) = service.sent("POST", TRAIN)
    assert _body(req) == {"llm": {"provider_model": "openai/gpt-4o-mini", "api_key": KEY, "temperature": 0.3}}
    assert req.headers["Content-Type"] == "application/json"
    assert KEY not in req.headers["Idempotency-Key"]


def test_start_training_without_llm_uses_the_configs_key(service):
    service.on("POST", TRAIN, (202, STARTED))
    _client().start_training(7)
    (req,) = service.sent("POST", TRAIN)
    assert _body(req) == {}
    assert req.headers["Content-Type"] == "application/json"


def test_start_training_takes_a_training_model_or_an_endpoint(service):
    service.on("POST", TRAIN, (202, STARTED))
    client = _client()
    client.start_training(7, llm=TrainingModel(provider_model="anthropic/claude-x", api_key=KEY, max_tokens=4000))
    client.start_training(7, llm=Endpoint(provider_model="gemini/gemini-2.5-flash", api_key=KEY))
    first, second = (_body(r)["llm"] for r in service.sent("POST", TRAIN))
    assert first == {"provider_model": "anthropic/claude-x", "api_key": KEY, "max_tokens": 4000}
    assert second == {"provider_model": "gemini/gemini-2.5-flash", "api_key": KEY}


@pytest.mark.parametrize(
    "llm, message",
    [
        ({"provider_model": "openai/gpt-4o-mini", "apikey": KEY}, "apikey: Extra inputs are not permitted"),
        ({"provider_model": "openai/gpt-4o-mini", "api_key": KEY, "temperature": KEY}, "temperature: "),
        ({"api_key": KEY}, "provider_model: Field required"),
        (Endpoint(provider_model="openai/x", api_key=KEY, api_base="https://proxy.test"), "does not take api_base"),
        (KEY, "llm must be a TrainingModel, an Endpoint or a dict"),
    ],
)
def test_a_bad_llm_is_refused_without_quoting_the_key(service, llm, message):
    with pytest.raises(ValidationError) as e:
        _client().start_training(7, llm=llm)
    assert message in e.value.info.message
    assert KEY not in str(e.value) + repr(e.value) + repr(e.value.info) + str(e.value.__cause__)
    assert service.requests == []


def test_the_key_never_shows(service, caplog):
    model = TrainingModel(provider_model="openai/gpt-4o-mini", api_key=KEY)
    endpoint = Endpoint(provider_model="openai/gpt-4o-mini", api_key=KEY)
    shown = [repr(model), str(model), str(model.model_dump()), model.model_dump_json(), repr(endpoint), str(endpoint)]
    assert not any(KEY in s for s in shown)

    caplog.set_level(logging.DEBUG)
    service.on("POST", TRAIN, (500, {"detail": "Internal error"}))
    with pytest.raises(ServiceUnavailableError) as e:
        _client().start_training(7, llm=model)
    assert KEY not in str(e.value) + repr(e.value.info)
    assert KEY not in caplog.text


def test_each_start_gets_its_own_key_and_retries_reuse_it(service):
    service.on("POST", TRAIN, (504, {"detail": "Timed out"}), (202, STARTED))
    client = _client()
    client.start_training(7, llm={"provider_model": "openai/x", "api_key": KEY})
    first, retry = service.sent("POST", TRAIN)
    assert first.headers["Idempotency-Key"] == retry.headers["Idempotency-Key"]
    assert _body(first) == _body(retry)

    client.start_training(7, llm={"provider_model": "openai/x", "api_key": KEY}, idempotency_key="start-2")
    assert service.sent("POST", TRAIN)[-1].headers["Idempotency-Key"] == "start-2"


def test_a_batch_already_training_names_the_run(service):
    service.on("POST", TRAIN, (409, {"detail": {"message": "This batch is already training.", "training_id": 2}}))
    with pytest.raises(TrainingInProgressError) as e:
        _client().start_training(7)
    assert (e.value.info.code, e.value.training_id) == ("training.batch_busy", 2)
    assert e.value.info.message == "This batch is already training."
    assert len(service.sent("POST", TRAIN)) == 1


def test_an_account_already_training_is_not_retried(service):
    service.on(
        "POST",
        TRAIN,
        (429, {"detail": {"message": "One API-started run at a time.", "training_id": 9}}, {"Retry-After": "60"}),
    )
    with pytest.raises(TrainingInProgressError) as e:
        _client().start_training(7)
    assert (e.value.info.code, e.value.training_id, e.value.retry_after) == ("training.account_busy", 9, 60.0)
    assert len(service.sent("POST", TRAIN)) == 1
    assert service.sleeps == []


def test_the_rate_limit_is_retried(service):
    service.on("POST", TRAIN, (429, {"detail": "Rate limit exceeded"}, {"Retry-After": "1"}), (202, STARTED))
    assert _client().start_training(7).training_id == 3
    assert len(service.sent("POST", TRAIN)) == 2
    assert service.sleeps == [1.0]


def test_a_start_still_in_flight_is_polled_then_raised(service):
    in_flight = {"error": "already_in_flight", "detail": "Still running.", "retry_after_s": 5}
    service.on("POST", TRAIN, (409, in_flight, {"Retry-After": "5"}))
    with pytest.raises(AlreadyInFlightError):
        _client().start_training(7)
    assert len(service.sent("POST", TRAIN)) == _retry.DEFAULT_IN_FLIGHT_MAX_ATTEMPTS


def test_too_few_reviewed(service):
    detail = {"message": "At least 10 reviewed documents are needed.", "reviewed": 4, "required": 10}
    service.on("POST", TRAIN, (422, {"detail": detail}))
    with pytest.raises(NotEnoughReviewedError) as e:
        _client().start_training(7)
    assert (e.value.reviewed, e.value.required, e.value.info.code) == (4, 10, "training.too_few_reviewed")
    assert "Save and complete" in e.value.info.hint


def test_a_bad_body_names_fields_not_values(service):
    detail = [
        {"loc": ["body", "llm", "provider_model"], "msg": "Field required", "type": "missing"},
        {"loc": ["body", "(unknown field)"], "msg": "Extra inputs are not permitted", "type": "extra_forbidden"},
    ]
    service.on("POST", TRAIN, (422, {"detail": detail}))
    with pytest.raises(ValidationError) as e:
        _client().start_training(7)
    assert e.value.info.message == (
        "llm.provider_model: Field required; (unknown field): Extra inputs are not permitted"
    )


@pytest.mark.parametrize(
    "status, detail, code",
    [
        (403, {"detail": "Training requires a paid account. Top up credits to get started."}, "training.insufficient_credits"),
        (403, "This API key's account has no workspace.", "training.forbidden"),
        (400, "Training does not support the provider 'mistral'.", "training.rejected"),
        (415, "Send application/json.", "training.rejected"),
    ],
)
def test_training_refusals(service, status, detail, code):
    service.on("POST", TRAIN, (status, {"detail": detail}))
    with pytest.raises(TrainingError) as e:
        _client().start_training(7)
    assert e.value.info.code == code
    assert e.value.info.message == (detail["detail"] if isinstance(detail, dict) else detail)


def test_training_not_available(service):
    service.on("POST", TRAIN, (503, {"detail": "Not available on this server."}))
    with pytest.raises(ServiceUnavailableError) as e:
        _client().start_training(7)
    assert e.value.info.code == "training.unavailable"


# ---------- training() and wait_for_training() ----------

RUN_PATH = "/v1/review-batches/7/training/3"


def _run(**changes) -> dict:
    return {**RUN, **changes}


def test_training_reads_the_run(service):
    service.on("GET", RUN_PATH, (200, RUN))
    run = _client().training(7, 3)
    assert (run.status, run.config_id, run.scores.untrained, run.scores.trained) == (
        "succeeded",
        "cfg-trained",
        0.61,
        0.88,
    )
    assert run.progress.percent == 100.0
    assert run.finished_at is not None


def test_training_not_found(service):
    service.on("GET", RUN_PATH, (404, {"detail": "No such run."}))
    with pytest.raises(NotFoundError) as e:
        _client().training(7, 3)
    assert e.value.info.code == "training.not_found"


@pytest.fixture
def clock(monkeypatch):
    """A fake clock for wait_for_training: sleeping advances it."""
    now = {"t": 0.0, "sleeps": []}

    async def fake_sleep(seconds: float) -> None:
        now["sleeps"].append(seconds)
        now["t"] += seconds

    monkeypatch.setattr(_review_batches, "_sleep", fake_sleep)
    monkeypatch.setattr(_review_batches, "_monotonic", lambda: now["t"])
    return now


def test_wait_returns_once_the_config_is_published(service, clock):
    pending = _run(status="succeeded", config_id=None, error="Publishing failed; retrying.", finished_at=None)
    service.on(
        "GET",
        RUN_PATH,
        (200, _run(status="queued", config_id=None, finished_at=None)),
        (200, _run(status="running", config_id=None, finished_at=None)),
        (200, pending),
        (200, RUN),
    )
    run = _client().wait_for_training(7, 3)
    assert run.config_id == "cfg-trained"
    assert clock["sleeps"] == [60.0, 60.0, 60.0]


def test_wait_raises_when_the_run_fails(service, clock):
    service.on("GET", RUN_PATH, (200, _run(status="running", config_id=None)), (200, _run(status="failed", config_id=None, error="Out of credits.")))
    with pytest.raises(TrainingError) as e:
        _client().wait_for_training(7, 3, poll_interval=30)
    assert (e.value.info.code, e.value.info.message) == ("training.failed", "Out of credits.")
    assert e.value.training.status == "failed"
    assert clock["sleeps"] == [30]


def test_wait_gives_up_on_a_config_that_is_never_published(service, clock):
    service.on("GET", RUN_PATH, (200, _run(config_id=None, error="Publishing failed.")))
    with pytest.raises(TrainingError) as e:
        _client().wait_for_training(7, 3, publish_timeout=300)
    assert e.value.info.code == "training.not_published"
    assert "Publishing failed." in e.value.info.message
    assert clock["t"] == 300


def test_wait_times_out(service, clock):
    service.on("GET", RUN_PATH, (200, _run(status="queued", config_id=None)))
    with pytest.raises(TrainingError) as e:
        _client().wait_for_training(7, 3, timeout=150)
    assert e.value.info.code == "training.wait_timeout"
    assert clock["sleeps"] == [60.0, 60.0, 30.0]


def test_wait_needs_a_positive_interval(service, clock):
    service.on("GET", RUN_PATH, (200, RUN))
    with pytest.raises(ValidationError):
        _client().wait_for_training(7, 3, poll_interval=0)
