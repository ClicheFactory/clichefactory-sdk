"""Check the agent docs against what really exists, per surface.

Each check returns a list of problems (empty when all is well), so a test can
show every one at once. Two things are checked:

* the operations table (:data:`OPERATIONS`): every call, parameter and response
  field it names, nested ones too (``llm.api_key``, ``scores.trained``);
* the examples: every ``curl`` call in the REST docs (method, path, form fields
  and JSON keys, nested ones under an object that declares its properties) and
  every ``client.…`` / ``cliche.…`` call in the Python docs (method and keyword
  arguments).
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import json
import re
import shlex
import typing
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from clichefactory.agent_docs._operations import OPERATIONS, SURFACES, Name
from clichefactory.agent_docs._render import WORKFLOWS, render_source

# Every file an agent reads: the frames of the published skill and each workflow.
_FRAMES = {"rest": ("frames/rest",), "python": ("frames/python",), "mcp": ()}


def rendered(surface: str) -> Iterator[tuple[str, str]]:
    """``(source name, text)`` for every source that renders for ``surface``."""
    for name in _FRAMES[surface]:
        yield name, render_source(name, surface)
    for w in WORKFLOWS:
        yield f"workflows/{w}", render_source(f"workflows/{w}", surface)


def code_blocks(text: str, *languages: str) -> Iterator[str]:
    """The bodies of fenced code blocks tagged with one of ``languages``."""
    pattern = re.compile(r"^(\s*)```(\w*)\n(.*?)^\1```", re.S | re.M)
    for m in pattern.finditer(text):
        if m.group(2) in languages:
            indent = len(m.group(1))
            yield "\n".join(line[indent:] for line in m.group(3).split("\n"))


# ── REST ──────────────────────────────────────────────────────────────────


def check_rest(openapi: Mapping[str, Any]) -> list[str]:
    """Problems with the REST side, against a public OpenAPI schema (FactoryServer's ``/openapi.json``)."""
    problems: list[str] = []
    paths = openapi.get("paths", {})
    for op in OPERATIONS.values():
        if not op.rest:
            problems += _surface_leaks(op.name, "rest", op.params, op.fields)
            continue
        method, path = op.rest.split(" ", 1)
        spec = paths.get(path, {}).get(method.lower())
        if spec is None:
            problems.append(f"{op.name}: {op.rest} is not in the public API")
            continue
        accepted = _request_names(openapi, spec)
        for key, name in op.params.items():
            if name.rest and name.rest not in accepted:
                problems.append(f"{op.name}: {op.rest} takes no {name.rest!r} (param {key})")
        returned = _response_names(openapi, spec)
        for key, name in op.fields.items():
            if name.rest and name.rest not in returned:
                problems.append(f"{op.name}: {op.rest} returns no {name.rest!r} (field {key})")

    for where, text in rendered("rest"):
        for block in code_blocks(text, "bash", "sh", "shell"):
            for call in _curl_calls(block):
                problems += [f"{where}: {p}" for p in _check_curl(openapi, call)]
    return problems


def _resolve(openapi: Mapping[str, Any], node: Any) -> Any:
    while isinstance(node, dict) and "$ref" in node:
        node = openapi["components"]["schemas"][node["$ref"].rsplit("/", 1)[-1]]
    return node


# How deep a dotted name may go (``llm.api_key`` is 2); also stops a recursive schema.
_MAX_DEPTH = 8


def _paths(openapi: Mapping[str, Any], schema: Any, prefix: str = "", depth: int = 0) -> set[str]:
    """Every property ``schema`` declares, nested ones dotted: ``{"llm", "llm.api_key", ...}``.

    Follows ``$ref``, ``allOf`` / ``anyOf`` / ``oneOf`` (so an optional object,
    ``anyOf: [object, null]``, is read) and an array's ``items``.
    """
    schema = _resolve(openapi, schema)
    if not isinstance(schema, dict) or depth > _MAX_DEPTH:
        return set()
    names: set[str] = set()
    for name, sub in schema.get("properties", {}).items():
        names.add(prefix + name)
        names |= _paths(openapi, sub, f"{prefix}{name}.", depth + 1)
    for key in ("allOf", "anyOf", "oneOf"):
        for sub in schema.get(key, []):
            names |= _paths(openapi, sub, prefix, depth + 1)
    if "items" in schema:
        names |= _paths(openapi, schema["items"], prefix, depth + 1)
    return names


def _request_names(openapi: Mapping[str, Any], spec: Mapping[str, Any]) -> set[str]:
    names = {p["name"] for p in spec.get("parameters", [])}
    for media in spec.get("requestBody", {}).get("content", {}).values():
        names |= _paths(openapi, media.get("schema"))
    return names


def _response_names(openapi: Mapping[str, Any], spec: Mapping[str, Any]) -> set[str]:
    """What any success answer returns: ``200``, ``201``, ``202`` (a job accepted), ..."""
    names: set[str] = set()
    for status, response in spec.get("responses", {}).items():
        if not str(status).startswith("2"):
            continue
        for media in response.get("content", {}).values():
            names |= _paths(openapi, media.get("schema"))
    return names


@dataclasses.dataclass
class _Curl:
    method: str
    path: str
    form: list[str]
    json_keys: list[str]
    problems: list[str]


def _curl_calls(block: str) -> Iterator[_Curl]:
    joined = re.sub(r"\\\n\s*", " ", block)
    for line in joined.split("\n"):
        start = line.find("curl ")
        if start < 0 or "api.clichefactory.com" not in line:
            continue
        try:
            words = shlex.split(line[start:])
        except ValueError as e:
            yield _Curl("", "", [], [], [f"cannot parse curl call ({e}): {line.strip()}"])
            continue
        for stop, word in enumerate(words):
            if word in (">", ">>", "|", "&&", ";"):
                words = words[:stop]
                break
        method, path, form, keys, problems = "", "", [], [], []
        i = 1
        while i < len(words):
            w = words[i]
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if w == "-X":
                method, i = nxt, i + 2
                continue
            if w in ("-F", "--form", "--form-string"):
                form.append(nxt.split("=", 1)[0])
                i += 2
                continue
            if w in ("-d", "--data", "--data-raw"):
                try:
                    body = json.loads(nxt)
                    keys += list(_json_paths(body)) if isinstance(body, dict) else []
                except json.JSONDecodeError:
                    problems.append(f"the JSON body is not valid JSON: {nxt}")
                i += 2
                continue
            if w in ("-H", "--header", "-o", "--output"):
                i += 2
                continue
            if m := re.match(r"https://api\.clichefactory\.com(/[^?\s]*)", w):
                path = m.group(1)
            i += 1
        if not method:
            method = "POST" if form or keys else "GET"
        yield _Curl(method.upper(), path, form, keys, problems)


def _json_paths(body: Mapping[str, Any], prefix: str = "") -> Iterator[str]:
    """The keys of a JSON body, nested ones dotted: ``{"llm": {"api_key": ...}}`` → llm, llm.api_key."""
    for key, value in body.items():
        yield prefix + key
        if isinstance(value, dict):
            yield from _json_paths(value, f"{prefix}{key}.")


def _check_curl(openapi: Mapping[str, Any], call: _Curl) -> list[str]:
    if call.problems:
        return call.problems
    for template, ops in openapi.get("paths", {}).items():
        if re.fullmatch(re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(template)), call.path):
            spec = ops.get(call.method.lower())
            if spec is None:
                return [f"the example calls {call.method} {call.path}, which takes no {call.method}"]
            accepted = _request_names(openapi, spec)
            return [
                f"the example sends {name!r} to {call.method} {template}, which takes no such field"
                for name in call.form + call.json_keys
                if name not in accepted and _declared(name, accepted)
            ]
    return [f"the example calls {call.method} {call.path}, which is not in the public API"]


def _declared(name: str, accepted: set[str]) -> bool:
    """Whether the schema lists the keys at ``name``'s level.

    A top-level key always is. ``json_schema.properties`` is not: ``json_schema``
    is a free-form object whose keys are the caller's, so only keys under an
    object that declares its properties (``llm.*``) are checked.
    """
    parent = name.rpartition(".")[0]
    return not parent or any(a.startswith(parent + ".") for a in accepted)


# ── Python ────────────────────────────────────────────────────────────────


def _python_namespace() -> dict[str, Any]:
    import clichefactory
    from clichefactory.cliche import Cliche
    from clichefactory.client import Client

    ns = {name: getattr(clichefactory, name) for name in dir(clichefactory) if name[:1].isupper()}
    ns.update(Client=Client, Cliche=Cliche, factory=clichefactory.factory)
    return ns


# A method whose **kwargs are passed on to another one.
_FORWARDS = {
    "Cliche.extract_batch_async": "Cliche.extract_async",
    "Client.to_markdown_batch_async": "Client.to_markdown_async",
}


def _parameters(ns: Mapping[str, Any], target: str) -> set[str] | None:
    """Keyword names ``Class.method`` accepts, or None when it does not exist."""
    cls_name, _, method = target.partition(".")
    fn = getattr(ns.get(cls_name), method, None)
    if fn is None:
        return None
    sig = inspect.signature(fn)
    names = {
        p.name
        for p in sig.parameters.values()
        if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and p.name != "self"
    }
    if target in _FORWARDS:
        names |= _parameters(ns, _FORWARDS[target]) or set()
    return names


def _attributes(cls: Any) -> set[str]:
    if hasattr(cls, "model_fields"):
        return set(cls.model_fields)
    if dataclasses.is_dataclass(cls):
        return {f.name for f in dataclasses.fields(cls)}
    return set(getattr(cls, "__annotations__", {}))


def _has_attribute(cls: Any, dotted: str) -> bool:
    """Whether ``cls`` has ``dotted``: ``scores.trained`` is ``trained`` on the type of ``scores``."""
    head, _, rest = dotted.partition(".")
    if head not in _attributes(cls):
        return False
    if not rest:
        return True
    return any(_has_attribute(t, rest) for t in _classes(_annotation(cls, head)))


def _annotation(cls: Any, attr: str) -> Any:
    if hasattr(cls, "model_fields"):
        return cls.model_fields[attr].annotation
    return typing.get_type_hints(cls).get(attr)


def _classes(annotation: Any) -> Iterator[type]:
    """The classes in an annotation: ``Scores | None`` → Scores, ``list[Item]`` → Item."""
    args = typing.get_args(annotation)
    if args:
        for arg in args:
            yield from _classes(arg)
    elif isinstance(annotation, type):
        yield annotation


def _cli_commands() -> set[str]:
    import argparse

    from clichefactory.cli import build_parser

    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


def check_python() -> list[str]:
    """Problems with the Python side, against this package's signatures and models."""
    ns = _python_namespace()
    problems: list[str] = []
    for op in OPERATIONS.values():
        if not op.python:
            problems += _surface_leaks(op.name, "python", op.params, op.fields)
            continue
        target = op.python[1]
        if target.startswith("cli:"):
            if target[4:] not in _cli_commands():
                problems.append(f"{op.name}: the CLI has no {target[4:]!r} command")
            continue
        accepted = _parameters(ns, target)
        if accepted is None:
            problems.append(f"{op.name}: {target} does not exist")
            continue
        for key, name in op.params.items():
            if not name.python:
                continue
            owner, _, arg = name.python.rpartition(":")
            names = _parameters(ns, owner) if owner else accepted
            if names is None or arg not in names:
                problems.append(f"{op.name}: {owner or target} takes no {arg!r} (param {key})")
        for key, name in op.fields.items():
            if not name.python:
                continue
            cls_name, _, attr = name.python.partition(".")
            if not _has_attribute(ns.get(cls_name), attr):
                problems.append(f"{op.name}: {cls_name} has no {attr!r} (field {key})")

    for where, text in rendered("python"):
        for block in code_blocks(text, "python"):
            problems += [f"{where}: {p}" for p in _check_python_block(ns, block)]
    return problems


def _check_python_block(ns: Mapping[str, Any], block: str) -> list[str]:
    try:
        tree = ast.parse(block)
    except SyntaxError as e:
        return [f"an example is not valid Python ({e.msg}, line {e.lineno})"]
    problems = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "factory":
            target = None
            names = set(inspect.signature(ns["factory"]).parameters)
        elif isinstance(func, ast.Attribute) and (owner := _receiver(func.value)):
            target = f"{owner}.{func.attr}"
            names = _parameters(ns, f"{target}_async")
            if names is None:
                names = _parameters(ns, target)
            if names is None:
                problems.append(f"the example calls {target}(), which does not exist")
                continue
        else:
            continue
        for kw in node.keywords:
            if kw.arg and kw.arg not in names:
                problems.append(f"the example passes {kw.arg}= to {target or 'factory'}(), which takes no such argument")
    return problems


def _receiver(node: ast.AST) -> str | None:
    """``client`` → Client, ``cliche`` or ``client.cliche(...)`` → Cliche."""
    if isinstance(node, ast.Name):
        return {"client": "Client", "cliche": "Cliche"}.get(node.id)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "cliche"
        and _receiver(node.func.value) == "Client"
    ):
        return "Cliche"
    return None


# ── MCP ───────────────────────────────────────────────────────────────────


def check_mcp(tools: Mapping[str, Iterable[str]]) -> list[str]:
    """Problems with the MCP side, against ``{tool name: its parameter names}`` from the running server."""
    tools = {name: set(params) for name, params in tools.items()}
    problems: list[str] = []
    for op in OPERATIONS.values():
        if not op.mcp:
            problems += _surface_leaks(op.name, "mcp", op.params, op.fields)
            continue
        if op.mcp not in tools:
            problems.append(f"{op.name}: the MCP server has no {op.mcp!r} tool")
            continue
        for key, name in op.params.items():
            if name.mcp and name.mcp not in tools[op.mcp]:
                problems.append(f"{op.name}: the {op.mcp} tool takes no {name.mcp!r} (param {key})")
    return problems


def _surface_leaks(op: str, surface: str, *tables: Mapping[str, Name]) -> list[str]:
    """A parameter or field spelled for a surface the operation is not on."""
    return [
        f"{op}: {key} has a {surface} name, but {op} is not on {surface}"
        for table in tables
        for key, name in table.items()
        if getattr(name, surface)
    ]


__all__ = ["SURFACES", "check_mcp", "check_python", "check_rest", "code_blocks", "rendered"]
