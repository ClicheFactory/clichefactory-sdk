"""Render the agent docs' Markdown for one surface.

The sources are Markdown with four additions, all resolved here:

* ``::: rest python`` … ``:::`` keeps the lines between for the listed
  surfaces only (``rest``, ``python``, ``mcp``). Blocks do not nest.
* ``{op:draft}``, ``{param:extract.config_id}`` and ``{field:draft.json_schema}``
  become that surface's spelling, in backticks (bare inside a code block),
  from :data:`~clichefactory.agent_docs.OPERATIONS`. A name the surface does not
  have is an error, so surface-specific text has to sit in a block.
  ``{path:extract}`` is the REST path alone, for URLs in examples.
* ``<!-- include: workflows -->`` inserts every workflow, in order;
  ``<!-- include: reference/schema -->`` one source file. ``level=3`` makes the
  included file's top headings ``###``.
* Any other ``<!-- comment -->`` is a note for whoever edits the source and is
  dropped.
"""

from __future__ import annotations

import re
from importlib import resources

from clichefactory.agent_docs._operations import OPERATIONS, SURFACES

# The workflows, in the order every surface shows them.
WORKFLOWS: tuple[str, ...] = (
    "draft-then-extract",
    "production-config",
    "customise",
    "batches-and-emails",
    "when-it-fails",
)


class AgentDocsError(ValueError):
    """A source names something that does not exist, or uses the markup wrongly."""


_REF = re.compile(r"\{(op|param|field|path):([a-z_]+)(?:\.([a-z_]+))?\}")
_INCLUDE = re.compile(r"^<!--\s*include:\s*([a-z/_-]+)(?:\s+level=([1-6]))?\s*-->\s*$")
_COMMENT = re.compile(r"<!--(?!\s*include:).*?-->", re.S)
_BLOCK_OPEN = re.compile(r"^:::\s+([a-z ]+?)\s*$")
_BLOCK_CLOSE = re.compile(r"^:::\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})(\s)")


def source(name: str) -> str:
    """The raw text of one source file, e.g. ``"workflows/draft-then-extract"``."""
    path = resources.files("clichefactory.agent_docs").joinpath(*f"{name}.md".split("/"))
    if not path.is_file():
        raise AgentDocsError(f"no agent docs source {name!r}")
    return path.read_text(encoding="utf-8")


def render(text: str, surface: str, *, where: str = "<text>") -> str:
    """Render Markdown source ``text`` for ``surface``."""
    if surface not in SURFACES:
        raise AgentDocsError(f"unknown surface {surface!r}; expected one of {SURFACES}")
    text = _COMMENT.sub("", text)
    text = _select_blocks(text, surface, where)
    text = _expand_includes(text, surface, where)
    text = _resolve_refs(text, surface, where)
    return _tidy(text)


def render_source(name: str, surface: str, *, level: int | None = None) -> str:
    """Render one source file (``"workflows/draft-then-extract"``) for ``surface``."""
    out = render(source(name), surface, where=name)
    return shift_headings(out, level) if level else out


def render_workflows(surface: str, *, level: int = 2) -> str:
    """Every workflow for ``surface``, in order, top headings at ``level``."""
    return _tidy(
        "\n\n".join(render_source(f"workflows/{w}", surface, level=level) for w in WORKFLOWS)
    )


def shift_headings(text: str, level: int) -> str:
    """Move every heading so the highest ones are at ``level``; code blocks are left alone."""
    lines = text.split("\n")
    levels = [len(m.group(1)) for m in _headings(lines)]
    if not levels:
        return text
    delta = level - min(levels)
    if max(levels) + delta > 6:
        raise AgentDocsError(f"headings would go below level 6 at level={level}")
    in_code = False
    out = []
    for line in lines:
        if _FENCE.match(line):
            in_code = not in_code
        elif not in_code and (m := _HEADING.match(line)):
            line = "#" * (len(m.group(1)) + delta) + line[len(m.group(1)) :]
        out.append(line)
    return "\n".join(out)


def _headings(lines: list[str]):
    in_code = False
    for line in lines:
        if _FENCE.match(line):
            in_code = not in_code
        elif not in_code and (m := _HEADING.match(line)):
            yield m


def _select_blocks(text: str, surface: str, where: str) -> str:
    out: list[str] = []
    keep: bool | None = None  # None: outside a block
    for n, line in enumerate(text.split("\n"), 1):
        if m := _BLOCK_OPEN.match(line):
            if keep is not None:
                raise AgentDocsError(f"{where}:{n}: blocks do not nest")
            surfaces = m.group(1).split()
            unknown = set(surfaces) - set(SURFACES)
            if unknown:
                raise AgentDocsError(f"{where}:{n}: unknown surface(s) {sorted(unknown)}")
            keep = surface in surfaces
        elif _BLOCK_CLOSE.match(line):
            if keep is None:
                raise AgentDocsError(f"{where}:{n}: ':::' closes no block")
            keep = None
        elif keep is None or keep:
            out.append(line)
    if keep is not None:
        raise AgentDocsError(f"{where}: a ':::' block is not closed")
    return "\n".join(out)


def _expand_includes(text: str, surface: str, where: str) -> str:
    out: list[str] = []
    for line in text.split("\n"):
        m = _INCLUDE.match(line)
        if not m:
            out.append(line)
            continue
        target, level = m.group(1), int(m.group(2)) if m.group(2) else None
        if target == "workflows":
            out.append(render_workflows(surface, level=level or 2))
        else:
            try:
                out.append(render_source(target, surface, level=level))
            except AgentDocsError as e:
                raise AgentDocsError(f"{where}: {e}") from None
    return "\n".join(out)


def _resolve_refs(text: str, surface: str, where: str) -> str:
    out: list[str] = []
    in_code = False
    for n, line in enumerate(text.split("\n"), 1):
        if _FENCE.match(line):
            in_code = not in_code
            out.append(line)
            continue
        out.append(
            _REF.sub(lambda m: _spell(m, surface, f"{where}:{n}", bare=in_code), line)
        )
    return "\n".join(out)


def _spell(m: re.Match[str], surface: str, where: str, *, bare: bool) -> str:
    kind, op_name, member = m.group(1), m.group(2), m.group(3)
    op = OPERATIONS.get(op_name)
    if op is None:
        raise AgentDocsError(f"{where}: unknown operation {op_name!r} in {m.group(0)}")
    if kind in ("op", "path"):
        if member:
            raise AgentDocsError(f"{where}: {m.group(0)} takes no member")
        if kind == "path":
            if surface != "rest" or not op.rest:
                raise AgentDocsError(f"{where}: {m.group(0)} is REST only")
            text = op.rest.split(" ", 1)[1]
            return text
        text = op.spelling(surface)
        if text is None:
            raise AgentDocsError(f"{where}: {op_name!r} has no {surface} form; put it in a block")
    else:
        if not member:
            raise AgentDocsError(f"{where}: {m.group(0)} needs a member, e.g. {{{kind}:{op_name}.name}}")
        table = op.params if kind == "param" else op.fields
        name = table.get(member)
        if name is None:
            raise AgentDocsError(f"{where}: {op_name!r} has no {kind} {member!r}")
        text = name.on(surface)
        if text is None:
            raise AgentDocsError(
                f"{where}: {kind} {op_name}.{member} has no {surface} form; put it in a block"
            )
    return text if bare else f"`{text}`"


def _tidy(text: str) -> str:
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n") + "\n"
