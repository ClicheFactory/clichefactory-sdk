# Agent docs

How a coding agent or an assistant uses ClicheFactory, written once. Everything
an agent reads about the workflows is rendered from the files here:

| Output | Surface | Where it is generated |
| --- | --- | --- |
| The published skill (`SKILL.md`, `rest.md`, `python.md`) | `rest`, `python` | `skills/clichefactory-api/` in this repo; `clichefactory skill` writes it into a user's project |
| `llms.txt` (its workflow sections) | `rest` | Emio (ClicheFactory/ClicheFactory), `manage.py render_agent_docs` |
| `skills/clichefactory/SKILL.md`, `integrations/openclaw/SKILL.md`, the server's instructions | `mcp` | clichefactory-mcp, `scripts/render_docs.py` |

Each of those repos keeps its generated copy and has a test that fails when the
copy differs from what the installed `clichefactory` renders. So after a change
here and a release, bumping the pin downstream fails until the copy is
regenerated, and nothing drifts unnoticed.

## Files

- `workflows/*.md`: the workflows, in the order `WORKFLOWS` (in `_render.py`) gives.
- `reference/*.md`: facts every surface states the same way (how schemas behave, which files are read).
- `frames/*.md`: the published skill's pages, which include the above.
- `_operations.py`: every call, parameter and response field the sources may name, per surface.
  A name one level down is dotted (`scores.trained`, `llm.api_key`); the checks follow it
  through the schema and the models, and the docs show it whole.

## Markup

Markdown, plus:

- `{op:draft}` → `` `POST /v1/models/draft` `` (rest), `` `client.draft_model()` `` (python), `` `draft_model` `` (mcp).
- `{param:extract.extraction_mode}` → `` `mode` `` (rest, python) or `` `extraction_mode` `` (mcp). `{field:draft.json_schema}` names a response field the same way.
- A name a surface does not have is an error. Put surface-specific text in a block:

  ```
  ::: rest python
  Only in the REST and Python docs.
  :::
  ```

- `<!-- include: reference/schema -->` inserts another source; `<!-- include: workflows level=3 -->` inserts every workflow with its top headings at `###`.
- Other `<!-- comments -->` are notes for editors and are dropped.

Code examples are written out in full (`curl …`, `client.cliche(...).extract(...)`).
They are checked too: every `curl` call's method, path, form fields and JSON
keys against the public OpenAPI schema, and every `client.…` / `cliche.…` call's
method and keyword arguments against this package.

## Checks

- `check_rest(openapi)`: against FactoryServer's public `/openapi.json`. This
  repo runs it on `tests/fixtures/public_openapi.json`
  (`scripts/update_openapi_snapshot.py` refreshes it); FactoryServer runs it on
  the schema it serves.
- `check_python()`: against this package's signatures and models.
- `check_mcp(tools)`: against the MCP server's tools, run by clichefactory-mcp.

## After editing

```bash
uv run python scripts/render_agent_docs.py   # this repo's copy of the skill
uv run pytest tests/test_agent_docs.py
```

Then, after the release, regenerate downstream (see the table above).
