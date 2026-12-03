"""Tests for the ClicheFactory CLI argument parsing, config, and command routing."""
from __future__ import annotations

import json
import os
import textwrap
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from clichefactory._config import CLIConfig, LocalConfig, ServiceConfig, load_config, save_config
from clichefactory.cli import build_parser, cmd_doctor, main


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class TestArgParsing:
    def test_no_command_shows_help(self, capsys):
        with pytest.raises(SystemExit) as exc:
            main([])
        assert exc.value.code == 0

    def test_version_flag(self, capsys):
        with pytest.raises(SystemExit) as exc:
            main(["--version"])
        assert exc.value.code == 0
        assert "clichefactory" in capsys.readouterr().out

    def test_extract_requires_schema_or_config(self, tmp_path, capsys):
        doc = tmp_path / "doc.pdf"
        doc.write_bytes(b"%PDF-1.4")
        with pytest.raises(SystemExit) as exc:
            main(["extract", str(doc)])
        assert exc.value.code == 1
        assert "Pass --schema or --config-id" in capsys.readouterr().err

    def test_extract_parses_config_id(self):
        args = build_parser().parse_args(["extract", "a.pdf", "--config-id", "cfg-8e42"])
        assert args.config_id == "cfg-8e42"
        assert args.schema is None

    def test_extract_batch_parses_config_id(self):
        args = build_parser().parse_args(["extract-batch", "a.pdf", "b.pdf", "--config-id", "cfg-8e42"])
        assert args.config_id == "cfg-8e42"
        assert args.schema is None

    def test_extract_parses_all_flags(self):
        parser = build_parser()
        args = parser.parse_args([
            "extract", "invoice.pdf",
            "--schema", "schema.json",
            "--extraction-mode", "fast",
            "--mode", "local",
            "--model", "openai/gpt-4o",
            "--model-api-key", "sk-xxx",
            "--ocr-engine", "rapidocr",
            "--lang", "deu+eng",
            "--output", "result.json",
        ])
        assert args.command == "extract"
        assert args.file == "invoice.pdf"
        assert args.schema == "schema.json"
        assert args.extraction_mode == "fast"
        assert args.client_mode == "local"
        assert args.model == "openai/gpt-4o"
        assert args.model_api_key == "sk-xxx"
        assert args.ocr_engine == "rapidocr"
        assert args.lang == "deu+eng"
        assert args.output == "result.json"

    def test_extract_batch_accepts_multiple_files(self):
        parser = build_parser()
        args = parser.parse_args([
            "extract-batch", "a.pdf", "b.pdf", "c.pdf",
            "--schema", "schema.json",
            "--max-concurrency", "10",
        ])
        assert args.command == "extract-batch"
        assert args.files == ["a.pdf", "b.pdf", "c.pdf"]
        assert args.max_concurrency == 10

    def test_to_markdown_parses_flags(self):
        parser = build_parser()
        args = parser.parse_args([
            "to-markdown", "doc.pdf",
            "--conversion-mode", "fast",
            "--ocr-engine", "tesseract",
            "--lang", "deu+eng",
            "--output", "out.md",
        ])
        assert args.command == "to-markdown"
        assert args.file == "doc.pdf"
        assert args.conversion_mode == "fast"
        assert args.ocr_engine == "tesseract"
        assert args.lang == "deu+eng"
        assert args.output == "out.md"

    def test_to_markdown_batch_accepts_files(self):
        parser = build_parser()
        args = parser.parse_args([
            "to-markdown-batch", "a.pdf", "b.pdf",
            "--max-concurrency", "3",
        ])
        assert args.command == "to-markdown-batch"
        assert args.files == ["a.pdf", "b.pdf"]
        assert args.max_concurrency == 3

    def test_configure_local_flag(self):
        parser = build_parser()
        args = parser.parse_args(["configure", "--local"])
        assert args.command == "configure"
        assert args.local is True

    def test_doctor_command(self):
        parser = build_parser()
        args = parser.parse_args(["doctor"])
        assert args.command == "doctor"

    def test_invalid_extraction_mode_rejected(self):
        with pytest.raises(SystemExit):
            build_parser().parse_args(["extract", "f.pdf", "--schema", "s.json", "--extraction-mode", "bogus"])

    def test_invalid_ocr_engine_rejected(self):
        with pytest.raises(SystemExit):
            build_parser().parse_args(["extract", "f.pdf", "--schema", "s.json", "--ocr-engine", "bogus"])


# ---------------------------------------------------------------------------
# Config file
# ---------------------------------------------------------------------------

class TestConfig:
    def test_save_and_load_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.setattr("clichefactory._config._CONFIG_DIR", tmp_path)
        monkeypatch.setattr("clichefactory._config._CONFIG_FILE", tmp_path / "config.toml")

        cfg = CLIConfig(
            default_mode="local",
            service=ServiceConfig(api_key="cliche-abc123", base_url="https://api.example.com"),
            local=LocalConfig(
                model="openai/gpt-4o",
                api_key="sk-test",
                ocr_model="openai/gpt-4o-mini",
                ocr_api_key="sk-ocr",
            ),
        )
        save_config(cfg)

        loaded = load_config()
        assert loaded.default_mode == "local"
        assert loaded.service.api_key == "cliche-abc123"
        assert loaded.service.base_url == "https://api.example.com"
        assert loaded.local.model == "openai/gpt-4o"
        assert loaded.local.api_key == "sk-test"
        assert loaded.local.ocr_model == "openai/gpt-4o-mini"
        assert loaded.local.ocr_api_key == "sk-ocr"

    def test_load_missing_file_returns_defaults(self, tmp_path, monkeypatch):
        monkeypatch.setattr("clichefactory._config._CONFIG_DIR", tmp_path)
        monkeypatch.setattr("clichefactory._config._CONFIG_FILE", tmp_path / "nonexistent.toml")

        cfg = load_config()
        assert cfg.default_mode == "service"
        assert cfg.service.api_key == ""
        assert cfg.local.model == ""

    def test_save_without_ocr_model_omits_section(self, tmp_path, monkeypatch):
        monkeypatch.setattr("clichefactory._config._CONFIG_DIR", tmp_path)
        monkeypatch.setattr("clichefactory._config._CONFIG_FILE", tmp_path / "config.toml")

        cfg = CLIConfig(
            default_mode="service",
            service=ServiceConfig(api_key="cliche-key"),
            local=LocalConfig(model="gemini/gemini-3-flash-preview", api_key="key"),
        )
        save_config(cfg)

        content = (tmp_path / "config.toml").read_text()
        assert "ocr_model" not in content


# ---------------------------------------------------------------------------
# Config resolution (precedence)
# ---------------------------------------------------------------------------

class TestConfigResolution:
    def test_cli_flag_wins_over_env_and_config(self, monkeypatch):
        from clichefactory._config import resolve_api_key

        monkeypatch.setenv("CLICHEFACTORY_API_KEY", "env-key")
        cfg = CLIConfig(service=ServiceConfig(api_key="config-key"))

        assert resolve_api_key(cli_flag="cli-key", cfg=cfg) == "cli-key"

    def test_env_wins_over_config(self, monkeypatch):
        from clichefactory._config import resolve_api_key

        monkeypatch.setenv("CLICHEFACTORY_API_KEY", "env-key")
        cfg = CLIConfig(service=ServiceConfig(api_key="config-key"))

        assert resolve_api_key(cli_flag=None, cfg=cfg) == "env-key"

    def test_config_used_when_no_cli_or_env(self, monkeypatch):
        from clichefactory._config import resolve_api_key

        monkeypatch.delenv("CLICHEFACTORY_API_KEY", raising=False)
        cfg = CLIConfig(service=ServiceConfig(api_key="config-key"))

        assert resolve_api_key(cli_flag=None, cfg=cfg) == "config-key"

    def test_model_resolution_precedence(self, monkeypatch):
        from clichefactory._config import resolve_model

        monkeypatch.delenv("CLICHEFACTORY_LLM_MODEL_NAME", raising=False)
        monkeypatch.delenv("LLM_MODEL_NAME", raising=False)

        cfg = CLIConfig(local=LocalConfig(model="config-model"))
        assert resolve_model(cli_flag="cli-model", cfg=cfg) == "cli-model"
        assert resolve_model(cli_flag=None, cfg=cfg) == "config-model"

        monkeypatch.setenv("LLM_MODEL_NAME", "env-model")
        assert resolve_model(cli_flag=None, cfg=cfg) == "env-model"

    def test_ocr_key_falls_back_to_model_key(self, monkeypatch):
        from clichefactory._config import resolve_ocr_api_key

        monkeypatch.delenv("CLICHEFACTORY_OCR_API_KEY", raising=False)
        monkeypatch.delenv("OCR_API_KEY", raising=False)
        cfg = CLIConfig(local=LocalConfig(ocr_api_key=""))

        result = resolve_ocr_api_key(cli_flag=None, cfg=cfg, model_api_key="main-key")
        assert result == "main-key"


# ---------------------------------------------------------------------------
# Doctor command
# ---------------------------------------------------------------------------

class TestDoctor:
    def test_doctor_runs_without_error(self, capsys, tmp_path, monkeypatch):
        monkeypatch.setattr("clichefactory._config._CONFIG_DIR", tmp_path)
        monkeypatch.setattr("clichefactory._config._CONFIG_FILE", tmp_path / "config.toml")

        parser = build_parser()
        args = parser.parse_args(["doctor"])

        # doctor may exit with 0 or 1 depending on deps; just check it doesn't crash
        try:
            cmd_doctor(args)
        except SystemExit:
            pass

        output = capsys.readouterr().out
        assert "ClicheFactory Doctor" in output
        assert "Summary:" in output


# ---------------------------------------------------------------------------
# Extract command (with mocked SDK)
# ---------------------------------------------------------------------------

class TestExtractCommand:
    def test_extract_missing_file_exits(self, capsys):
        with pytest.raises(SystemExit):
            main(["extract", "/nonexistent/file.pdf", "--schema", "schema.json"])

    def test_extract_missing_schema_exits(self, tmp_path, capsys):
        doc = tmp_path / "test.pdf"
        doc.write_bytes(b"%PDF-1.4")
        with pytest.raises(SystemExit):
            main(["extract", str(doc), "--schema", "/nonexistent/schema.json"])

    def test_extract_invalid_schema_json_exits(self, tmp_path, capsys):
        doc = tmp_path / "test.pdf"
        doc.write_bytes(b"%PDF-1.4")
        schema = tmp_path / "schema.json"
        schema.write_text("{invalid", encoding="utf-8")
        with pytest.raises(SystemExit):
            main(["extract", str(doc), "--schema", str(schema)])


# ---------------------------------------------------------------------------
# extract / extract-batch with a saved config (--config-id)
# ---------------------------------------------------------------------------

def _upload_result():
    return type("R", (), {"file_uri": "s3://bucket/uploaded.pdf", "document_id": "doc-1"})()


@pytest.fixture
def service_extract(monkeypatch, tmp_path):
    """The CLI against a mocked service, with a local default and a default model.

    The configured default mode is local and LLM_MODEL_NAME is set, so the
    tests show that --config-id runs on the service and that neither default
    leaks into a config's extraction.
    """
    from clichefactory._config import CLIConfig, LocalConfig

    monkeypatch.setenv("CLICHEFACTORY_API_KEY", "cliche-test")
    monkeypatch.setenv("LLM_MODEL_NAME", "openai/gpt-4o-mini")
    monkeypatch.delenv("CLICHEFACTORY_LLM_MODEL_NAME", raising=False)
    cfg = CLIConfig(default_mode="local", local=LocalConfig(model="gemini/gemini-3-flash-preview"))
    monkeypatch.setattr("clichefactory.cli.load_config", lambda: cfg)

    svc = AsyncMock(return_value={"result": {"number": "INV-1", "total": "10"}, "status": "success"})
    upload = AsyncMock(return_value=_upload_result())
    monkeypatch.setattr("clichefactory._service.service_extract_via_canonical", svc)
    monkeypatch.setattr("clichefactory._upload.presign_and_upload_file", upload)

    docs = []
    for name in ("a.pdf", "b.pdf"):
        d = tmp_path / name
        d.write_bytes(b"%PDF-1.4")
        docs.append(str(d))
    return svc, docs, tmp_path


class TestExtractWithConfig:
    def test_extract_with_config_id(self, service_extract, capsys):
        svc, docs, _ = service_extract
        main(["extract", docs[0], "--config-id", "cfg-8e42"])

        assert json.loads(capsys.readouterr().out) == {"number": "INV-1", "total": "10"}
        kwargs = svc.call_args.kwargs
        assert kwargs["config_id"] == "cfg-8e42"
        assert kwargs["schema"] is None  # the config brings it
        assert kwargs["mode"] is None  # and its mode
        assert kwargs["llm"] is None  # and its model: no default from env or the config file

    def test_explicit_flags_override_the_config(self, service_extract, capsys):
        svc, docs, tmp_path = service_extract
        schema = tmp_path / "schema.json"
        schema.write_text(json.dumps({"type": "object", "properties": {"number": {"type": "string"}}}))
        main([
            "extract", docs[0], "--config-id", "cfg-8e42", "--schema", str(schema),
            "--extraction-mode", "robust", "--model", "openai/gpt-4o", "--model-api-key", "sk-x",
        ])

        kwargs = svc.call_args.kwargs
        assert kwargs["config_id"] == "cfg-8e42"
        assert kwargs["schema"] == {"type": "object", "properties": {"number": {"type": "string"}}}
        assert kwargs["mode"] == "robust"
        assert kwargs["llm"].provider_model == "openai/gpt-4o"

    def test_config_id_is_trimmed(self, service_extract, capsys):
        svc, docs, _ = service_extract
        main(["extract", docs[0], "--config-id", " cfg-8e42 "])
        assert svc.call_args.kwargs["config_id"] == "cfg-8e42"

    def test_empty_config_id(self, service_extract, capsys):
        svc, docs, _ = service_extract
        with pytest.raises(SystemExit) as exc:
            main(["extract", docs[0], "--config-id", " "])
        assert exc.value.code == 1
        assert "--config-id is empty" in capsys.readouterr().err
        svc.assert_not_called()

    def test_config_id_refuses_local_mode(self, service_extract, capsys):
        svc, docs, _ = service_extract
        with pytest.raises(SystemExit) as exc:
            main(["extract", docs[0], "--config-id", "cfg-8e42", "--mode", "local"])
        assert exc.value.code == 1
        assert "needs service mode" in capsys.readouterr().err
        svc.assert_not_called()

    def test_without_config_id_the_default_model_still_applies(self, service_extract, capsys):
        svc, docs, tmp_path = service_extract
        schema = tmp_path / "schema.json"
        schema.write_text(json.dumps({"type": "object", "properties": {"number": {"type": "string"}}}))
        main(["extract", docs[0], "--schema", str(schema), "--mode", "service"])
        assert svc.call_args.kwargs["llm"].provider_model == "openai/gpt-4o-mini"

    def test_extract_batch_with_config_id(self, service_extract, capsys):
        svc, docs, _ = service_extract
        main(["extract-batch", *docs, "--config-id", "cfg-8e42"])

        out = json.loads(capsys.readouterr().out)
        assert [r["file"] for r in out] == docs
        assert all(r["result"] == {"number": "INV-1", "total": "10"} for r in out)
        assert svc.call_count == 2
        assert {c.kwargs["config_id"] for c in svc.call_args_list} == {"cfg-8e42"}
        assert all(c.kwargs["schema"] is None and c.kwargs["llm"] is None for c in svc.call_args_list)
