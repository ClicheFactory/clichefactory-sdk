"""What the workflows may name: each operation, its parameters and response fields, per surface.

A workflow never spells a call itself. It writes ``{op:draft}``,
``{param:extract.config_id}`` or ``{field:draft.json_schema}``, and the
renderer looks the name up here for the surface it renders. A name that is not
in this table, or that a surface does not have, is an error when the docs are
rendered, and every name in the table is checked against the real thing:

* ``rest``: FactoryServer's public OpenAPI schema (:func:`check_rest`), in this
  repo's tests against a snapshot and in FactoryServer's own tests against the
  schema it serves;
* ``python``: this package's signatures and models (:func:`check_python`);
* ``mcp``: the MCP server's tools (:func:`check_mcp`, run by clichefactory-mcp).

So a workflow cannot name a call or a parameter that does not exist.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SURFACES: tuple[str, ...] = ("rest", "python", "mcp")


@dataclass(frozen=True)
class Name:
    """One parameter or response field, as each surface spells it (``None``: not on that surface).

    ``python`` is the argument (or attribute) name. A parameter that belongs to
    another callable than the operation's is written ``"Client.cliche:schema"``;
    a field is written ``"ModelDraft.json_schema"`` (the model that carries it).

    A name one level down is dotted: ``rest="scores.trained"``,
    ``python="Training.scores.trained"``. The checks follow the path through the
    schema (or the models), and the docs show it whole: ``scores.trained``.
    """

    rest: str | None = None
    python: str | None = None
    mcp: str | None = None

    def on(self, surface: str) -> str | None:
        """The name as ``surface`` writes it.

        Python drops the owner: ``"Client.cliche:schema"`` → ``schema``,
        ``"Training.scores.trained"`` → ``scores.trained``.
        """
        value = getattr(self, surface)
        if value is None or surface != "python":
            return value
        value = value.rsplit(":", 1)[-1]
        return value.split(".", 1)[-1]


@dataclass(frozen=True)
class Operation:
    """One thing an agent can do, and how each surface spells it.

    ``rest`` is ``"METHOD /path"``. ``python`` is ``(shown, target)``: what the
    docs show (``client.draft_model()``) and the callable whose signature the
    parameters are checked against (``Client.draft_model_async``), or
    ``"cli:<command>"`` for a CLI command. ``mcp`` is the tool name.
    """

    name: str
    rest: str | None = None
    python: tuple[str, str] | None = None
    mcp: str | None = None
    params: dict[str, Name] = field(default_factory=dict)
    fields: dict[str, Name] = field(default_factory=dict)

    def spelling(self, surface: str) -> str | None:
        if surface == "rest":
            return self.rest
        if surface == "python":
            return self.python[0] if self.python else None
        if surface == "mcp":
            return self.mcp
        raise ValueError(f"unknown surface {surface!r}")


def _same(name: str) -> Name:
    return Name(rest=name, python=name, mcp=name)


OPERATIONS: dict[str, Operation] = {
    op.name: op
    for op in (
        Operation(
            "draft",
            rest="POST /v1/models/draft",
            python=("client.draft_model()", "Client.draft_model_async"),
            mcp="draft_model",
            params={
                "description": _same("description"),
                "current_model": _same("current_model"),
                "language": _same("language"),
            },
            fields={
                "json_schema": Name(rest="json_schema", python="ModelDraft.json_schema", mcp="json_schema"),
                "model": Name(rest="model", python="ModelDraft.model", mcp="model"),
                "summary": Name(rest="summary", python="ModelDraft.summary", mcp="summary"),
                "notes": Name(rest="notes", python="ModelDraft.notes", mcp="notes"),
            },
        ),
        Operation(
            "extract",
            rest="POST /v1/extract",
            python=("cliche.extract()", "Cliche.extract_async"),
            mcp="extract",
            params={
                "file": _same("file"),
                "file_uri": Name(rest="file_uri"),
                # In Python the schema (a Pydantic model or a dict) is bound to the cliche.
                "schema": Name(rest="schema", python="Client.cliche:schema", mcp="schema"),
                "config_id": _same("config_id"),
                "extraction_mode": Name(rest="mode", python="mode", mcp="extraction_mode"),
                "allow_partial": Name(rest="allow_partial", python="allow_partial"),
                "include_cost": Name(python="return_cost", mcp="include_cost"),
            },
            fields={
                "result": Name(rest="result", mcp="result"),
                "status": Name(rest="status"),
                "validation_errors": Name(
                    rest="validation_errors",
                    python="PartialExtraction.validation_errors",
                    mcp="validation_errors",
                ),
                "cost": Name(rest="cost", mcp="cost"),
            },
        ),
        Operation(
            "extract_batch",
            python=("cliche.extract_batch()", "Cliche.extract_batch_async"),
            params={
                "files": Name(python="files"),
                "max_concurrency": Name(python="max_concurrency"),
            },
        ),
        Operation(
            "to_markdown",
            rest="POST /v1/to-markdown",
            python=("client.to_markdown()", "Client.to_markdown_async"),
            mcp="to_markdown",
            params={"file": _same("file")},
            fields={"markdown": Name(rest="markdown")},
        ),
        Operation(
            "list_configs",
            rest="GET /v1/configs",
            python=("client.configs()", "Client.configs_async"),
            mcp="list_configs",
            fields={
                "configs": Name(rest="configs", mcp="configs"),
            },
        ),
        Operation(
            "get_config",
            rest="GET /v1/configs/{config_id}",
            python=("client.config()", "Client.config_async"),
            mcp="list_configs",
            params={"config_id": _same("config_id")},
            fields={
                "config_id": Name(rest="config_id", python="ConfigDetail.config_id", mcp="config_id"),
                "name": Name(rest="name", python="ConfigDetail.name", mcp="name"),
                "json_schema": Name(rest="json_schema", python="ConfigDetail.json_schema", mcp="json_schema"),
            },
        ),
        Operation(
            "balance",
            rest="GET /v1/billing/balance",
            python=("client.balance()", "Client.balance_async"),
            mcp="balance",
            fields={
                "balance_credits": Name(
                    rest="balance_credits", python="Balance.balance_credits", mcp="balance_credits"
                ),
                "pages_remaining": Name(
                    rest="pages_remaining", python="Balance.pages_remaining", mcp="pages_remaining"
                ),
                "free_extraction_pages_remaining": Name(
                    rest="free_extraction_pages_remaining",
                    python="Balance.free_extraction_pages_remaining",
                    mcp="free_extraction_pages_remaining",
                ),
            },
        ),
        Operation(
            "presign",
            rest="POST /v1/uploads/presign",
            params={
                "filename": Name(rest="filename"),
                "content_type": Name(rest="content_type"),
                "content_length": Name(rest="content_length"),
            },
            fields={
                "upload_url": Name(rest="upload_url"),
                "headers": Name(rest="headers"),
                "file_uri": Name(rest="file_uri"),
            },
        ),
        Operation(
            "doctor",
            python=("clichefactory doctor", "cli:doctor"),
            mcp="doctor",
        ),
        # Customising: a review batch, reviewed by a person, then trained (#25).
        Operation(
            "create_review_batch",
            rest="POST /v1/review-batches",
            python=("client.create_review_batch()", "Client.create_review_batch_async"),
            mcp="create_review_batch",
            params={
                # REST: multipart parts; Python and MCP: local paths, uploaded first.
                "files": _same("files"),
                "file_uris": Name(rest="file_uris", python="file_uris"),
                "schema": Name(rest="json_schema", python="schema", mcp="schema"),
                "model": _same("model"),
                "config_id": _same("config_id"),
                "name": _same("name"),
            },
            fields={
                "batch_id": Name(rest="batch_id", python="ReviewBatch.batch_id", mcp="batch_id"),
                "review_url": Name(rest="review_url", python="ReviewBatch.review_url", mcp="review_url"),
                "status": Name(rest="status", python="ReviewBatch.status", mcp="status"),
            },
        ),
        Operation(
            "get_review_batch",
            rest="GET /v1/review-batches/{batch_id}",
            python=("client.review_batch()", "Client.review_batch_async"),
            mcp="get_review_batch",
            params={"batch_id": _same("batch_id")},
            fields={
                "status": Name(rest="status", python="ReviewBatch.status", mcp="status"),
                "error": Name(rest="error", python="ReviewBatch.error", mcp="error"),
                "review_url": Name(rest="review_url", python="ReviewBatch.review_url", mcp="review_url"),
                "total": Name(rest="items.total", python="ReviewBatch.items.total", mcp="items.total"),
                "failed": Name(rest="items.failed", python="ReviewBatch.items.failed", mcp="items.failed"),
                "reviewed": Name(
                    rest="items.reviewed", python="ReviewBatch.items.reviewed", mcp="items.reviewed"
                ),
                "corrected": Name(
                    rest="items.corrected", python="ReviewBatch.items.corrected", mcp="items.corrected"
                ),
            },
        ),
        Operation(
            "start_training",
            rest="POST /v1/review-batches/{batch_id}/training",
            python=("client.start_training()", "Client.start_training_async"),
            mcp="start_training",
            params={
                "batch_id": _same("batch_id"),
                "llm": Name(rest="llm", python="llm"),
                # On MCP the key comes from the server's environment, never a tool argument:
                # an argument ends up in the conversation.
                "provider_model": Name(rest="llm.provider_model", mcp="provider_model"),
                "api_key": Name(rest="llm.api_key"),
                "idempotency_key": Name(rest="Idempotency-Key", python="idempotency_key"),
            },
            fields={
                "training_id": Name(rest="training_id", python="Training.training_id", mcp="training_id"),
                "status": Name(rest="status", python="Training.status", mcp="status"),
            },
        ),
        Operation(
            "get_training",
            rest="GET /v1/review-batches/{batch_id}/training/{training_id}",
            python=("client.training()", "Client.training_async"),
            mcp="get_training",
            params={"batch_id": _same("batch_id"), "training_id": _same("training_id")},
            fields={
                "status": Name(rest="status", python="Training.status", mcp="status"),
                "error": Name(rest="error", python="Training.error", mcp="error"),
                "percent": Name(
                    rest="progress.percent", python="Training.progress.percent", mcp="progress.percent"
                ),
                "untrained": Name(
                    rest="scores.untrained", python="Training.scores.untrained", mcp="scores.untrained"
                ),
                "trained": Name(rest="scores.trained", python="Training.scores.trained", mcp="scores.trained"),
                "config_id": Name(rest="config_id", python="Training.config_id", mcp="config_id"),
            },
        ),
        Operation(
            "wait_for_training",
            python=("client.wait_for_training()", "Client.wait_for_training_async"),
            params={"poll_interval": Name(python="poll_interval"), "timeout": Name(python="timeout")},
        ),
    )
}
