"""client.draft_model() and the CLI's `draft` command (POST /v1/models/draft)."""
from __future__ import annotations

import json
from functools import partial
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from clichefactory import Endpoint, ModelDraft, factory
from clichefactory._retry import request_with_retries
from clichefactory._service import _schema_to_canonical
from clichefactory.errors import (
    AuthenticationError,
    ConfigurationError,
    ModelDraftError,
    ServiceUnavailableError,
)

MODEL = {
    "root_model": "Invoice",
    "definitions": [
        {
            "name": "Invoice",
            "fields": [
                {"name": "number", "type": "text", "required": True},
                {"name": "lines", "type": "list_of_models", "target_model": "Line"},
            ],
        },
        {"name": "Line", "fields": [{"name": "amount", "type": "float"}]},
    ],
}
# The shape aio-server returns for POST /v1/models/draft.
DRAFT_RESPONSE = {
    "model": MODEL,
    "json_schema": {
        "type": "object",
        "properties": {
            "number": {"type": "string"},
            "lines": {"type": "array", "items": {"$ref": "#/$defs/Line"}},
        },
        "required": ["number"],
        "$defs": {"Line": {"type": "object", "properties": {"amount": {"type": "number"}}}},
    },
    "summary": "Invoice number and its lines.",
    "notes": [{"field": "Line.amount", "kind": "check", "message": "Net or gross?"}],
    "language": "en",
    "credits_used": 10,
    "cost_summary": {"total_cost_usd": 0.01},  # admin-only on the server; never surfaced
}


@pytest.fixture
def service(monkeypatch):
    """Route the SDK's httpx calls to a handler; records the requests."""
    requests: list[httpx.Request] = []
    state = {"status": 200, "body": DRAFT_RESPONSE}

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(state["status"], json=state["body"])

    real = httpx.AsyncClient
    monkeypatch.setattr(
        "clichefactory._service.httpx.AsyncClient",
        partial(real, transport=httpx.MockTransport(handler)),
    )
    # Retries on 5xx back off; don't actually sleep in tests.
    monkeypatch.setattr(
        "clichefactory._service.request_with_retries",
        partial(request_with_retries, sleep=AsyncMock()),
    )
    return state, requests


def _client(**kwargs):
    return factory(mode="service", api_key="cf-key", base_url="http://svc.test", **kwargs)


# ---------- SDK ----------


def test_draft_returns_schema_model_and_notes(service):
    _, requests = service
    draft = _client().draft_model("Invoices: number and line amounts")
    assert isinstance(draft, ModelDraft)
    assert draft.json_schema["properties"]["number"] == {"type": "string"}
    assert draft.model == MODEL
    assert draft.summary == "Invoice number and its lines."
    assert draft.notes[0].field == "Line.amount" and draft.notes[0].kind == "check"
    assert draft.credits_used == 10
    assert "cost_summary" not in draft.model_dump()

    (req,) = requests
    assert req.method == "POST"
    assert str(req.url) == "http://svc.test/v1/models/draft"
    assert req.headers["X-API-KEY"] == "cf-key"
    assert json.loads(req.content) == {"description": "Invoices: number and line amounts"}


def test_the_drafted_schema_is_accepted_for_extraction(service):
    draft = _client().draft_model("invoices")
    canonical = _schema_to_canonical(draft.json_schema)
    assert canonical


def test_the_same_draft_request_sends_the_same_idempotency_key(service):
    _, requests = service
    client = _client()
    client.draft_model("invoices")
    client.draft_model("invoices")
    client.draft_model("receipts")
    keys = [r.headers["Idempotency-Key"] for r in requests]
    assert keys[0] == keys[1] != keys[2]


def test_refine_sends_the_earlier_model_back(service):
    _, requests = service
    client = _client()
    first = client.draft_model("invoices")
    client.draft_model("Also the VAT number", current_model=first, language="sl")
    client.draft_model("Also the due date", current_model=first.model)
    second, third = (json.loads(r.content) for r in requests[1:])
    assert second == {"description": "Also the VAT number", "current_model": MODEL, "language": "sl"}
    assert third["current_model"] == MODEL


def test_byok_model_on_the_client_goes_to_the_draft(service):
    _, requests = service
    _client(model=Endpoint(provider_model="openai/gpt-4o", api_key="sk-x")).draft_model("invoices")
    body = json.loads(requests[0].content)
    assert body["config"] == {"extraction": {"provider_model": "openai/gpt-4o", "api_key": "sk-x"}}


def test_draft_needs_service_mode():
    client = factory(mode="local", model=Endpoint(provider_model="openai/gpt-4o", api_key="k"))
    with pytest.raises(ConfigurationError) as e:
        client.draft_model("invoices")
    assert e.value.info.code == "client.service_required"


def test_invalid_description_is_a_draft_error_with_the_problems(service):
    state, _ = service
    state["status"] = 422
    state["body"] = {
        "detail": {
            "detail": "Could not draft a valid model from this description. Try rephrasing it.",
            "problems": ["Invoice has no fields"],
        }
    }
    with pytest.raises(ModelDraftError) as e:
        _client().draft_model("stuff")
    assert e.value.info.code == "draft.invalid"
    assert "Try rephrasing" in e.value.info.message
    assert "Invoice has no fields" in e.value.info.hint


def test_request_validation_422_is_rejected(service):
    state, _ = service
    state["status"] = 422
    state["body"] = {"detail": [{"loc": ["body", "description"], "msg": "too long"}]}
    with pytest.raises(ModelDraftError) as e:
        _client().draft_model("x" * 5000)
    assert e.value.info.code == "draft.rejected"
    assert "too long" in e.value.info.hint


def test_low_balance_is_a_draft_error(service):
    state, _ = service
    state["status"] = 403
    state["body"] = {"detail": "Insufficient credit balance"}
    with pytest.raises(ModelDraftError) as e:
        _client().draft_model("invoices")
    assert e.value.info.code == "draft.insufficient_credits"


def test_bad_key(service):
    state, _ = service
    state["status"] = 401
    state["body"] = {"detail": "Invalid API key"}
    with pytest.raises(AuthenticationError):
        _client().draft_model("invoices")


def test_provider_failure_is_retried_then_reported(service):
    state, requests = service
    state["status"] = 502
    state["body"] = {"detail": "Model draft failed: provider error"}
    with pytest.raises(ServiceUnavailableError) as e:
        _client().draft_model("invoices")
    assert e.value.info.code == "service.model_draft_failed"
    assert len(requests) > 1  # retried, with the same idempotency key
    assert len({r.headers["Idempotency-Key"] for r in requests}) == 1


# ---------- CLI ----------


def _run_cli(argv, capsys, *, model=None, model_key=None):
    from clichefactory.cli import main

    with patch("clichefactory.cli.load_config") as cfg:
        cfg.return_value = MagicMock(default_mode="local", api_key=None, base_url=None)
        with patch("clichefactory.cli.resolve_api_key", return_value="cf-key"), \
             patch("clichefactory.cli.resolve_base_url", return_value="http://svc.test"), \
             patch("clichefactory.cli.resolve_model", side_effect=lambda cli_flag, cfg: cli_flag or model), \
             patch("clichefactory.cli.resolve_model_api_key", side_effect=lambda cli_flag, cfg: cli_flag or model_key):
            main(argv)
    return capsys.readouterr()


def test_cli_draft_prints_the_schema_and_the_notes(service, capsys):
    _, requests = service
    out = _run_cli(["draft", "invoices: number, lines"], capsys)
    assert json.loads(out.out) == DRAFT_RESPONSE["json_schema"]
    assert "Drafted: Invoice number and its lines." in out.err
    assert "[check] Line.amount: Net or gross?" in out.err
    assert "Credits used: 10" in out.err
    assert len(requests) == 1  # service mode although the configured default is local


def test_cli_draft_writes_a_schema_extract_can_read(service, capsys, tmp_path):
    from clichefactory.cli import _load_schema

    schema_file = tmp_path / "schema.json"
    model_file = tmp_path / "model.json"
    out = _run_cli(
        ["draft", "invoices", "-o", str(schema_file), "--save-model", str(model_file)], capsys
    )
    assert _load_schema(str(schema_file)) == DRAFT_RESPONSE["json_schema"]
    assert json.loads(model_file.read_text()) == MODEL
    assert f"--refine {model_file}" in out.err


@pytest.mark.parametrize("saved", ["model", "whole draft"])
def test_cli_draft_refine(service, capsys, tmp_path, saved):
    _, requests = service
    f = tmp_path / "saved.json"
    f.write_text(json.dumps(MODEL if saved == "model" else DRAFT_RESPONSE))
    _run_cli(["draft", "Also the VAT number", "--refine", str(f), "--language", "de"], capsys)
    body = json.loads(requests[0].content)
    assert body == {"description": "Also the VAT number", "current_model": MODEL, "language": "de"}


def test_cli_draft_refine_rejects_other_files(service, capsys, tmp_path):
    f = tmp_path / "schema.json"
    f.write_text(json.dumps(DRAFT_RESPONSE["json_schema"]))
    with pytest.raises(SystemExit):
        _run_cli(["draft", "x", "--refine", str(f)], capsys)
    assert "is not a draft" in capsys.readouterr().err


def test_cli_draft_json(service, capsys):
    data = json.loads(_run_cli(["draft", "invoices", "--json"], capsys).out)
    assert set(data) == {"json_schema", "model", "summary", "notes", "language", "credits_used"}


def test_cli_draft_byok(service, capsys):
    _, requests = service
    _run_cli(["draft", "invoices", "--model", "openai/gpt-4o", "--model-api-key", "sk-x"], capsys)
    body = json.loads(requests[0].content)
    assert body["config"]["extraction"] == {"provider_model": "openai/gpt-4o", "api_key": "sk-x"}


def test_cli_draft_error(service, capsys):
    state, _ = service
    state["status"] = 403
    state["body"] = {"detail": "Insufficient credit balance"}
    with pytest.raises(SystemExit):
        _run_cli(["draft", "invoices"], capsys)
    err = capsys.readouterr().err
    assert "Not enough credits" in err
    assert "client.balance()" in err
