"""client.configs() / client.config(config_id): list and read saved configs."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from functools import partial
from unittest.mock import MagicMock

import httpx
import pytest

from clichefactory import Config, ConfigDetail, NotFoundError, factory
from clichefactory.errors import (
    AuthenticationError,
    ClicheFactoryError,
    ConfigurationError,
    ServiceUnavailableError,
)

# The shape aio-server returns for one entry of GET /v1/configs.
CONFIG = {
    "config_id": "cfg-8e42",
    "tenant_id": "42",
    "name": "Invoices",
    "extraction_mode": "robust",
    "has_schema": True,
    "artifact_id": None,
    "model_name": "gemini/gemini-2.5-flash",
    "has_byok_key": True,
    "max_tokens": 4096,
    "temperature": 0.0,
    "allow_partial": True,
    "created_at": "2026-11-30T10:00:00Z",
    "updated_at": "2026-12-01T09:30:00Z",
}
OLDER = {
    "config_id": "cfg-1a2b",
    "tenant_id": "42",
    "name": "Receipts",
    "extraction_mode": None,
    "has_schema": False,
    "artifact_id": "art-7",
    "model_name": None,
    "has_byok_key": False,
    "max_tokens": None,
    "temperature": None,
    "allow_partial": None,
    "created_at": "2026-10-01T08:00:00Z",
    "updated_at": "2026-10-01T08:00:00Z",
}
SCHEMA = {
    "type": "object",
    "properties": {"number": {"type": "string"}, "total": {"type": "number"}},
}


@pytest.fixture
def service(monkeypatch):
    """Route the SDK's httpx calls to a handler; records the requests."""
    requests: list[httpx.Request] = []
    state = {"status": 200, "body": {"configs": [CONFIG, OLDER]}}

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(state["status"], json=state["body"])

    real = httpx.AsyncClient
    monkeypatch.setattr(
        "clichefactory._service.httpx.AsyncClient",
        partial(real, transport=httpx.MockTransport(handler)),
    )
    return state, requests


def _client():
    return factory(mode="service", api_key="cf-key", base_url="http://svc.test")


# ---------- configs() ----------


def test_configs_lists_the_api_keys_configs_in_server_order(service):
    _, requests = service
    configs = _client().configs()
    assert [c.config_id for c in configs] == ["cfg-8e42", "cfg-1a2b"]
    first, second = configs
    assert isinstance(first, Config) and not isinstance(first, ConfigDetail)
    assert first.name == "Invoices" and first.extraction_mode == "robust"
    assert first.has_schema and first.has_byok_key and first.allow_partial is True
    assert first.max_tokens == 4096 and first.temperature == 0.0
    assert isinstance(first.updated_at, datetime)
    assert second.extraction_mode is None and second.artifact_id == "art-7"
    assert second.allow_partial is None
    (req,) = requests
    assert req.method == "GET"
    assert str(req.url) == "http://svc.test/v1/configs"
    assert req.headers["X-API-KEY"] == "cf-key"


def test_configs_empty(service):
    state, _ = service
    state["body"] = {"configs": []}
    assert _client().configs() == []


def test_configs_async(service):
    configs = asyncio.run(_client().configs_async())
    assert configs[0].config_id == "cfg-8e42"


def test_configs_ignores_unknown_fields(service):
    state, _ = service
    state["body"] = {"configs": [{**CONFIG, "added_later": "x"}], "next_cursor": None}
    (cfg,) = _client().configs()
    assert not hasattr(cfg, "added_later")
    assert "added_later" not in cfg.model_dump()


def test_configs_invalid_key(service):
    state, _ = service
    state.update(status=401, body={"detail": "Invalid API key"})
    with pytest.raises(AuthenticationError):
        _client().configs()


def test_configs_admin_key_has_none(service):
    state, _ = service
    state.update(
        status=400,
        body={"detail": "The admin key has no configs of its own; use a tenant's API key."},
    )
    with pytest.raises(ConfigurationError) as exc:
        _client().configs()
    assert exc.value.info.code == "config.no_configs"


def test_configs_unexpected_body(service):
    state, _ = service
    state["body"] = [CONFIG]
    with pytest.raises(ServiceUnavailableError) as exc:
        _client().configs()
    assert exc.value.info.code == "service.invalid_response"


def test_configs_needs_service_mode():
    client = factory(mode="local", model=MagicMock())
    with pytest.raises(ConfigurationError):
        client.configs()


# ---------- config(config_id) ----------


def test_config_returns_the_config_with_its_schema(service):
    state, requests = service
    state["body"] = {**CONFIG, "json_schema": SCHEMA}
    cfg = _client().config("cfg-8e42")
    assert isinstance(cfg, ConfigDetail) and isinstance(cfg, Config)
    assert cfg.config_id == "cfg-8e42" and cfg.name == "Invoices"
    assert cfg.json_schema == SCHEMA
    (req,) = requests
    assert req.method == "GET"
    assert str(req.url) == "http://svc.test/v1/configs/cfg-8e42"
    assert req.headers["X-API-KEY"] == "cf-key"


def test_config_without_schema(service):
    state, _ = service
    state["body"] = {**OLDER, "json_schema": None}
    cfg = asyncio.run(_client().config_async("cfg-1a2b"))
    assert cfg.json_schema is None and cfg.artifact_id == "art-7"


def test_config_id_is_escaped_in_the_path(service):
    state, requests = service
    state["body"] = {**CONFIG, "json_schema": None}
    _client().config("cfg/../x")
    assert requests[0].url.raw_path == b"/v1/configs/cfg%2F..%2Fx"


def test_config_not_found(service):
    state, _ = service
    state.update(status=404, body={"detail": "Config not found: cfg-nope"})
    with pytest.raises(NotFoundError) as exc:
        _client().config("cfg-nope")
    assert isinstance(exc.value, ClicheFactoryError)
    assert exc.value.info.code == "config.not_found"
    assert "cfg-nope" in str(exc.value)


def test_config_invalid_key(service):
    state, _ = service
    state.update(status=401, body={"detail": "Invalid API key"})
    with pytest.raises(AuthenticationError):
        _client().config("cfg-8e42")


def test_config_admin_key_has_none(service):
    state, _ = service
    state.update(status=400, body={"detail": "The admin key has no configs of its own"})
    with pytest.raises(ConfigurationError) as exc:
        _client().config("cfg-8e42")
    assert exc.value.info.code == "config.no_configs"


@pytest.mark.parametrize("bad", ["", "   "])
def test_config_needs_an_id(service, bad):
    _, requests = service
    with pytest.raises(ConfigurationError) as exc:
        _client().config(bad)
    assert exc.value.info.code == "config.invalid_id"
    assert requests == []


def test_config_needs_service_mode():
    client = factory(mode="local", model=MagicMock())
    with pytest.raises(ConfigurationError):
        client.config("cfg-8e42")


def test_service_unreachable(monkeypatch):
    async def down(_send, **_kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr("clichefactory._service.request_with_retries", down)
    with pytest.raises(ServiceUnavailableError) as exc:
        _client().configs()
    assert exc.value.info.code == "service.unavailable"


# ---------- CLI ----------


def _run_cli(argv, capsys):
    from unittest.mock import patch

    from clichefactory.cli import main

    with patch("clichefactory.cli.load_config") as cfg:
        cfg.return_value = MagicMock(default_mode="local", api_key=None, base_url=None)
        with patch("clichefactory.cli.resolve_api_key", return_value="cf-key"), \
             patch("clichefactory.cli.resolve_base_url", return_value="http://svc.test"), \
             patch("clichefactory.cli.resolve_model", return_value=None), \
             patch("clichefactory.cli.resolve_model_api_key", return_value=None):
            main(argv)
    return capsys.readouterr()


def test_cli_configs_lists_a_table(service, capsys):
    _, requests = service
    out = _run_cli(["configs"], capsys).out.splitlines()
    assert out[0].split() == ["ID", "NAME", "MODE", "SCHEMA", "BYOK", "UPDATED"]
    assert out[1].split() == ["cfg-8e42", "Invoices", "robust", "yes", "yes", "2026-12-01", "09:30"]
    assert out[2].split() == ["cfg-1a2b", "Receipts", "default", "no", "no", "2026-10-01", "08:00"]
    # Service mode, even though the configured default is local.
    assert len(requests) == 1


def test_cli_configs_empty(service, capsys):
    state, _ = service
    state["body"] = {"configs": []}
    out = _run_cli(["configs"], capsys).out
    assert "No published configs" in out


def test_cli_configs_json(service, capsys):
    out = _run_cli(["configs", "--json"], capsys).out
    data = json.loads(out)
    assert [c["config_id"] for c in data] == ["cfg-8e42", "cfg-1a2b"]


def test_cli_config_prints_schema_to_stdout(service, capsys):
    state, requests = service
    state["body"] = {**CONFIG, "json_schema": SCHEMA}
    res = _run_cli(["configs", "cfg-8e42"], capsys)
    assert json.loads(res.out) == SCHEMA
    assert "Invoices (cfg-8e42)" in res.err
    assert "mode           robust" in res.err
    assert str(requests[0].url) == "http://svc.test/v1/configs/cfg-8e42"


def test_cli_config_schema_to_file(service, capsys, tmp_path):
    state, _ = service
    state["body"] = {**CONFIG, "json_schema": SCHEMA}
    target = tmp_path / "schema.json"
    _run_cli(["configs", "cfg-8e42", "-o", str(target)], capsys)
    assert json.loads(target.read_text()) == SCHEMA


def test_cli_config_without_schema(service, capsys):
    state, _ = service
    state["body"] = {**OLDER, "json_schema": None}
    res = _run_cli(["configs", "cfg-1a2b"], capsys)
    assert res.out == ""
    assert "schema         none" in res.err


def test_cli_config_json(service, capsys):
    state, _ = service
    state["body"] = {**CONFIG, "json_schema": SCHEMA}
    data = json.loads(_run_cli(["configs", "cfg-8e42", "--json"], capsys).out)
    assert data["config_id"] == "cfg-8e42" and data["json_schema"] == SCHEMA


def test_cli_config_not_found(service, capsys):
    state, _ = service
    state.update(status=404, body={"detail": "Config not found: cfg-nope"})
    with pytest.raises(SystemExit) as exc:
        _run_cli(["configs", "cfg-nope"], capsys)
    assert exc.value.code == 1
    assert "cfg-nope" in capsys.readouterr().err
