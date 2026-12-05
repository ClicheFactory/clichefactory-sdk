"""The agent docs: one source, rendered per surface, checked against what exists (#18)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from clichefactory import agent_docs
from clichefactory.agent_docs import (
    OPERATIONS,
    SURFACES,
    AgentDocsError,
    Name,
    check_mcp,
    check_python,
    check_rest,
    render,
)
from clichefactory.agent_docs import _contract
from clichefactory.cli import main as cli_main

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "tests" / "fixtures" / "public_openapi.json"

_spec = importlib.util.spec_from_file_location("render_agent_docs", ROOT / "scripts" / "render_agent_docs.py")
render_agent_docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_agent_docs)


@pytest.fixture(scope="module")
def openapi() -> dict:
    return json.loads(SNAPSHOT.read_text())


# ── The sources ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("surface", SURFACES)
def test_every_workflow_renders_for_every_surface(surface):
    text = agent_docs.render_workflows(surface)
    for marker in ("{op:", "{param:", "{field:", ":::", "<!--"):
        assert marker not in text, f"unrendered {marker!r} in the {surface} workflows"
    assert text.count("\n## ") + text.startswith("## ") == len(agent_docs.WORKFLOWS)


def test_the_published_skill_renders():
    files = agent_docs.skill_files()
    assert set(files) == {"SKILL.md", "rest.md", "python.md"}
    assert files["SKILL.md"].startswith("---\nname: clichefactory-api\ndescription: ")
    assert "POST /v1/extract" in files["rest.md"]
    assert "client.draft_model()" in files["python.md"]


def test_the_checked_in_skill_is_current():
    """skills/clichefactory-api/ is regenerated with scripts/render_agent_docs.py."""
    expected = agent_docs.skill_files(notice=render_agent_docs.HOW)
    actual = {p.name: p.read_text() for p in render_agent_docs.SKILL_DIR.iterdir() if p.is_file()}
    assert actual == expected, "run: uv run python scripts/render_agent_docs.py"


# ── The checks pass ──────────────────────────────────────────────────────


def test_rest_names_exist_in_the_public_api(openapi):
    assert check_rest(openapi) == []


def test_python_names_exist_in_this_package():
    assert check_python() == []


def test_mcp_check_passes_for_the_tools_the_docs_name():
    tools = {op.mcp: {n.mcp for n in op.params.values() if n.mcp} for op in OPERATIONS.values() if op.mcp}
    merged: dict[str, set[str]] = {}
    for name, params in tools.items():
        merged.setdefault(name, set()).update(params)
    assert check_mcp(merged) == []


# ── The checks catch drift ───────────────────────────────────────────────


def test_rest_check_catches_a_missing_parameter(openapi, monkeypatch):
    op = OPERATIONS["extract"]
    params = dict(op.params, config_id=Name(rest="saved_config", python="config_id", mcp="config_id"))
    monkeypatch.setitem(OPERATIONS, "extract", _replace(op, params=params))
    assert any("takes no 'saved_config'" in p for p in check_rest(openapi))


def test_rest_check_catches_a_removed_endpoint(openapi):
    broken = json.loads(json.dumps(openapi))
    del broken["paths"]["/v1/models/draft"]
    problems = check_rest(broken)
    assert any("POST /v1/models/draft is not in the public API" in p for p in problems)


def test_rest_check_reads_curl_examples(openapi):
    block = (
        'curl -s -X POST "https://api.clichefactory.com/v1/extract" \\\n'
        '  -H "X-API-KEY: $KEY" -F "file=@a.pdf" -F "schemas=<s.json"\n'
        "curl -s https://api.clichefactory.com/v1/nope\n"
        "curl -s -X POST https://api.clichefactory.com/v1/models/draft -d '{\"descr\": \"x\"}'\n"
    )
    problems = [p for call in _contract._curl_calls(block) for p in _contract._check_curl(openapi, call)]
    assert any("'schemas'" in p for p in problems)
    assert any("GET /v1/nope" in p for p in problems)
    assert any("'descr'" in p for p in problems)
    assert len(problems) == 3


def test_rest_check_matches_path_templates(openapi):
    (call,) = _contract._curl_calls('curl -s "https://api.clichefactory.com/v1/configs/cfg-123"')
    assert _contract._check_curl(openapi, call) == []


def test_rest_check_reads_every_success_answer(openapi):
    # Both POSTs answer 202 (accepted, the work runs on).
    spec = openapi["paths"]["/v1/review-batches"]["post"]
    assert {"batch_id", "review_url", "status"} <= _contract._response_names(openapi, spec)
    spec = openapi["paths"]["/v1/review-batches/{batch_id}/training"]["post"]
    assert {"training_id", "status"} <= _contract._response_names(openapi, spec)


def test_rest_check_follows_dotted_names(openapi):
    spec = openapi["paths"]["/v1/review-batches/{batch_id}/training"]["post"]
    # llm is optional (anyOf: [object, null]); its fields are one level down.
    assert {"llm", "llm.provider_model", "llm.api_key"} <= _contract._request_names(openapi, spec)
    spec = openapi["paths"]["/v1/review-batches/{batch_id}/training/{training_id}"]["get"]
    assert {"scores.trained", "progress.percent"} <= _contract._response_names(openapi, spec)


def test_rest_check_catches_a_missing_nested_name(openapi, monkeypatch):
    op = OPERATIONS["get_training"]
    fields = dict(op.fields, trained=Name(rest="scores.trained_score", python="Training.scores.trained"))
    monkeypatch.setitem(OPERATIONS, "get_training", _replace(op, fields=fields))
    assert any("returns no 'scores.trained_score'" in p for p in check_rest(openapi))


def test_rest_check_reads_nested_json_keys(openapi):
    url = "https://api.clichefactory.com/v1/review-batches"
    block = (
        f"curl -s -X POST {url}/7/training -d '{{\"llm\": {{\"provider\": \"openai\"}}}}'\n"
        # json_schema is free-form: its keys are the caller's, not the API's.
        f"curl -s -X POST {url} -d '{{\"file_uris\": [], \"json_schema\": {{\"type\": \"object\"}}}}'\n"
    )
    problems = [p for call in _contract._curl_calls(block) for p in _contract._check_curl(openapi, call)]
    assert problems == [
        "the example sends 'llm.provider' to POST /v1/review-batches/{batch_id}/training, "
        "which takes no such field"
    ]


def test_python_check_follows_dotted_fields(monkeypatch):
    op = OPERATIONS["get_training"]
    fields = dict(op.fields, trained=Name(rest="scores.trained", python="Training.scores.trained_score"))
    monkeypatch.setitem(OPERATIONS, "get_training", _replace(op, fields=fields))
    assert any("Training has no 'scores.trained_score'" in p for p in check_python())


def test_dotted_names_render_whole():
    src = "{field:get_training.trained} and {field:get_review_batch.reviewed}\n"
    assert render(src, "rest") == "`scores.trained` and `items.reviewed`\n"
    assert render(src, "python") == "`scores.trained` and `items.reviewed`\n"


def test_python_check_catches_a_renamed_argument(monkeypatch):
    op = OPERATIONS["draft"]
    params = dict(op.params, language=Name(rest="language", python="lang", mcp="language"))
    monkeypatch.setitem(OPERATIONS, "draft", _replace(op, params=params))
    assert any("takes no 'lang'" in p for p in check_python())


def test_python_check_reads_examples():
    ns = _contract._python_namespace()
    block = (
        "client.cliche(schema).extract(file='a.pdf', configid='cfg-1')\n"
        "client.draft_modle('x')\n"
        "cliche.extract_batch(files=[], max_concurrency=2, allow_partial=True)\n"
        "factory(api_key='k')\n"
    )
    problems = _contract._check_python_block(ns, block)
    assert any("configid=" in p for p in problems)
    assert any("Client.draft_modle()" in p for p in problems)
    assert len(problems) == 2  # extract_batch forwards allow_partial to extract


def test_mcp_check_catches_a_missing_tool_or_parameter():
    problems = check_mcp({"extract": {"file", "schema"}})
    assert any("no 'draft_model' tool" in p for p in problems)
    assert any("takes no 'config_id'" in p for p in problems)


# ── The markup ───────────────────────────────────────────────────────────


def test_surface_blocks_keep_only_their_surface():
    src = "a\n::: rest python\nb\n:::\n::: mcp\nc\n:::\nd\n"
    assert render(src, "rest") == "a\nb\nd\n"
    assert render(src, "mcp") == "a\nc\nd\n"


def test_refs_render_per_surface_and_bare_in_code():
    src = "Use {param:extract.extraction_mode}.\n```\nx {param:extract.extraction_mode}\n```\n"
    assert render(src, "rest") == "Use `mode`.\n```\nx mode\n```\n"
    assert render(src, "mcp").startswith("Use `extraction_mode`.")


@pytest.mark.parametrize(
    "src, message",
    [
        ("{op:nope}", "unknown operation"),
        ("{param:extract.nope}", "has no param"),
        ("{op:presign}", "has no python form"),
        ("{param:extract.file_uri}", "has no python form"),
        ("::: rest\n::: mcp\n:::\n:::", "do not nest"),
        ("::: rest\nx", "not closed"),
        (":::", "closes no block"),
        ("::: web\nx\n:::", "unknown surface"),
    ],
)
def test_markup_mistakes_are_errors(src, message):
    with pytest.raises(AgentDocsError, match=message):
        render(src, "python")


def test_include_shifts_headings_and_comments_are_dropped():
    out = render("# Top\n<!-- a note -->\n<!-- include: reference/schema level=3 -->\n", "rest")
    assert out.startswith("# Top\n\n### Schemas\n")
    assert "a note" not in out


def test_unknown_surface_is_an_error():
    with pytest.raises(AgentDocsError, match="unknown surface"):
        render("x", "web")


# ── The CLI ──────────────────────────────────────────────────────────────


def test_cli_skill_writes_the_skill(tmp_path):
    target = tmp_path / ".claude" / "skills" / "clichefactory-api"
    cli_main(["skill", "--dir", str(target)])
    assert {p.name for p in target.iterdir()} == {"SKILL.md", "rest.md", "python.md"}
    assert (target / "SKILL.md").read_text() == agent_docs.skill_files()["SKILL.md"]


def test_cli_skill_prints_one_surface(capsys):
    cli_main(["skill", "--print", "mcp"])
    assert "`draft_model`" in capsys.readouterr().out


def _replace(op, **changes):
    import dataclasses

    return dataclasses.replace(op, **changes)
