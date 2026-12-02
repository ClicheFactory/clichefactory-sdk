"""The published skill: what REST and Python users drop into Claude Code or another agent.

MCP users get the same guidance from the MCP server's tool descriptions; this
skill stands in for them. ``clichefactory skill`` writes it into a project.
"""

from __future__ import annotations

from pathlib import Path

from clichefactory.agent_docs._render import render_source

SKILL_NAME = "clichefactory-api"

# Where Claude Code looks for a project's skills.
DEFAULT_SKILL_DIR = Path(".claude") / "skills" / SKILL_NAME


def generated_notice(how: str) -> str:
    """A Markdown comment saying a file is generated, and how to regenerate it."""
    return (
        "<!-- Generated from the agent docs in the clichefactory package "
        f"(clichefactory/agent_docs); edit those, not this file. Regenerate: {how} -->"
    )


def with_notice(text: str, how: str) -> str:
    """``text`` with :func:`generated_notice` after its front matter (or at the top)."""
    notice = generated_notice(how)
    if text.startswith("---\n"):
        end = text.index("\n---\n", 4) + len("\n---\n")
        return f"{text[:end]}{notice}\n\n{text[end:].lstrip(chr(10))}"
    return f"{notice}\n\n{text}"


def skill_files(*, notice: str | None = None) -> dict[str, str]:
    """The skill's files, ``{relative path: text}``.

    ``notice`` (how to regenerate) adds a "generated, do not edit" comment to
    each file, for copies kept in a repository.
    """
    files = {
        "SKILL.md": render_source("frames/skill", "rest"),
        "rest.md": render_source("frames/rest", "rest"),
        "python.md": render_source("frames/python", "python"),
    }
    if notice:
        files = {path: with_notice(text, notice) for path, text in files.items()}
    return files


def write_skill(directory: str | Path = DEFAULT_SKILL_DIR, *, notice: str | None = None) -> list[Path]:
    """Write the skill's files into ``directory``, replacing earlier copies. Returns the paths."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in skill_files(notice=notice).items():
        path = directory / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written
