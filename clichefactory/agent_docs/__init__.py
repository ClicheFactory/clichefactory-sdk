"""How an agent uses ClicheFactory, written once and rendered per surface.

The workflows (draft a schema then extract, a saved config for production,
batches and emails, what to do when it fails) and the shared reference (how
schemas behave, which files are read) live here as Markdown, in
``workflows/`` and ``reference/``. They do not spell calls themselves: they
name operations from :data:`OPERATIONS`, and :func:`render` writes them for one
surface:

* ``"rest"``: HTTP calls. Emio's ``llms.txt`` and the published skill's ``rest.md``.
* ``"python"``: this SDK. The published skill's ``python.md``.
* ``"mcp"``: the MCP server's tools. Its two ``SKILL.md`` files and its
  instructions (clichefactory-mcp).

The names are checked against what exists: :func:`check_rest` against
FactoryServer's public OpenAPI schema, :func:`check_python` against this
package, :func:`check_mcp` against the MCP server's tools. Each consumer keeps
a generated copy and a test that fails when the copy differs from what the
installed package renders. ``README.md`` next to this file says how to edit.
"""

from __future__ import annotations

from clichefactory.agent_docs._contract import check_mcp, check_python, check_rest, rendered
from clichefactory.agent_docs._operations import OPERATIONS, SURFACES, Name, Operation
from clichefactory.agent_docs._render import (
    WORKFLOWS,
    AgentDocsError,
    render,
    render_source,
    render_workflows,
    shift_headings,
    source,
)
from clichefactory.agent_docs._skill import (
    DEFAULT_SKILL_DIR,
    SKILL_NAME,
    generated_notice,
    skill_files,
    with_notice,
    write_skill,
)

__all__ = [
    "DEFAULT_SKILL_DIR",
    "OPERATIONS",
    "SKILL_NAME",
    "SURFACES",
    "WORKFLOWS",
    "AgentDocsError",
    "Name",
    "Operation",
    "check_mcp",
    "check_python",
    "check_rest",
    "generated_notice",
    "render",
    "render_source",
    "render_workflows",
    "rendered",
    "shift_headings",
    "skill_files",
    "source",
    "with_notice",
    "write_skill",
]
