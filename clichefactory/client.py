from __future__ import annotations

import asyncio
import os
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

from pydantic import BaseModel

from clichefactory.errors import (
    AuthenticationError,
    ConfigurationError,
    ErrorInfo,
    ValidationError,
)
from clichefactory.types import (
    Balance,
    Config,
    ConfigDetail,
    ModelDraft,
    Endpoint,
    ParsingOptions,
    PostprocessFn,
    ResolverSpec,
    ReviewBatch,
    Training,
    TrainingModel,
)

T = TypeVar("T", bound=BaseModel)


ClientMode = Literal["service", "local"]


def _resolve_endpoint(
    *,
    current: Endpoint | None,
    legacy: Endpoint | None,
    current_name: str,
    legacy_name: str,
) -> Endpoint | None:
    if current is not None and legacy is not None:
        if current.model_dump(mode="json", exclude_none=True) != legacy.model_dump(
            mode="json", exclude_none=True
        ):
            raise ConfigurationError(
                ErrorInfo(
                    code="client.ambiguous_model_config",
                    message=(
                        f"Both `{current_name}` and legacy `{legacy_name}` were provided with different values."
                    ),
                    hint=f"Use only `{current_name}`.",
                )
            )
        return current
    if current is not None:
        return current
    if legacy is not None:
        warnings.warn(
            f"`{legacy_name}` is deprecated; use `{current_name}` instead.",
            DeprecationWarning,
            stacklevel=3,
        )
        return legacy
    return None


def factory(
    api_key: str | None = None,
    *,
    base_url: str | None = None,
    mode: ClientMode = "service",
    project: str | None = None,
    task: str | None = None,
    model: Endpoint | None = None,
    ocr_model: Endpoint | None = None,
    llm: Endpoint | None = None,
    ocr_llm: Endpoint | None = None,
    parsing: ParsingOptions | None = None,
) -> "Client":
    resolved_model = _resolve_endpoint(
        current=model,
        legacy=llm,
        current_name="model",
        legacy_name="llm",
    )
    resolved_ocr_model = _resolve_endpoint(
        current=ocr_model,
        legacy=ocr_llm,
        current_name="ocr_model",
        legacy_name="ocr_llm",
    )
    return Client(
        api_key=api_key,
        base_url=base_url,
        mode=mode,
        project=project,
        task=task,
        llm=resolved_model,
        ocr_llm=resolved_ocr_model,
        parsing=parsing,
    )


@dataclass(frozen=True, slots=True)
class Scope:
    tenant_id: str | None = None
    project_id: str | None = None
    task_id: str | None = None


class Client:
    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str | None,
        mode: ClientMode,
        project: str | None = None,
        task: str | None = None,
        llm: Endpoint | None,
        ocr_llm: Endpoint | None,
        parsing: ParsingOptions | None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._mode: ClientMode = mode
        self._project = project
        self._task = task
        self._llm = llm
        self._ocr_llm = ocr_llm
        self._parsing = parsing
        self._scope = Scope()

        if mode not in ("service", "local"):
            raise ConfigurationError(
                ErrorInfo(
                    code="client.invalid_mode",
                    message=f"Invalid mode: {mode!r}",
                    hint="Use mode='service' or mode='local'.",
                )
            )

    @property
    def mode(self) -> ClientMode:
        return self._mode

    @property
    def base_url(self) -> str | None:
        return self._base_url

    def require_service_auth(self) -> str:
        if self._mode != "service":
            raise ConfigurationError(
                ErrorInfo(
                    code="client.service_required",
                    message="This operation requires mode='service'.",
                )
            )
        if not self._api_key:
            raise AuthenticationError(
                ErrorInfo(
                    code="auth.missing_api_key",
                    message="Missing ClicheFactory API key.",
                    hint="Pass api_key=... to factory() (required for service mode calls).",
                )
            )
        return self._api_key

    def with_scope(
        self,
        *,
        tenant_id: str | None = None,
        project_id: str | None = None,
        task_id: str | None = None,
    ) -> "Client":
        warnings.warn(
            "with_scope() is deprecated. Pass project= and task= to factory(), "
            "or use artifact_id= on cliche() for trained extraction.",
            DeprecationWarning,
            stacklevel=2,
        )
        c = Client(
            api_key=self._api_key,
            base_url=self._base_url,
            mode=self._mode,
            project=self._project,
            task=self._task,
            llm=self._llm,
            ocr_llm=self._ocr_llm,
            parsing=self._parsing,
        )
        c._scope = Scope(
            tenant_id=tenant_id if tenant_id is not None else self._scope.tenant_id,
            project_id=project_id or self._scope.project_id,
            task_id=task_id or self._scope.task_id,
        )
        return c

    def cliche(
        self,
        schema: type[T] | dict[str, Any] | None = None,
        *,
        name: str | None = None,
        parsing: ParsingOptions | None = None,
        artifact_id: str | None = None,
        config_id: str | None = None,
        postprocess: PostprocessFn | None = None,
        resolvers: ResolverSpec | None = None,
    ) -> "clichefactory.cliche.Cliche[T]":
        """Create a :class:`~clichefactory.Cliche` bound to this client.

        Parameters
        ----------
        schema:
            Pydantic model class (or canonical schema dict) describing the
            fields to extract.  Optional: omit it to extract **schemaless**
            against a saved config (``config_id=``), in which case
            :meth:`~clichefactory.Cliche.extract` returns the raw result
            ``dict`` (the platform applies the config's schema).
        name:
            Optional label for the cliche (used in logging / Emio UI).
        parsing:
            Override parsing options for this cliche only.
        artifact_id:
            Trained pipeline artifact ID returned by Emio.  When set, the
            service uses the trained extractor instead of the generic LLM.
        config_id:
            Saved config ID (``cfg-...``) published from Emio.  The platform
            resolves its schema, mode, trained artifact, and BYOK model/key
            (service mode only).  Any inline ``schema``/``mode``/``model`` you
            also pass takes precedence over the config's values.  Can also be
            given per call as ``extract(config_id=...)``.
        postprocess:
            Optional callable applied to the extraction result **after** the
            built-in numeric coercion and **before** Pydantic validation.

            Processing pipeline::

                raw LLM dict
                → system coerce  (EU decimals, % suffix, currency, accounting negatives)
                → postprocess    (your hook, if provided)
                → Pydantic model_validate

            The function must accept and return ``dict[str, Any]``.  Use it
            for domain-specific cleanup that the built-in coercion does not
            cover — e.g. normalising date strings, resolving abbreviations, or
            merging split fields.

            Example::

                def fix_dates(result: dict) -> dict:
                    if isinstance(result.get("invoice_date"), str):
                        result["invoice_date"] = parse_date(result["invoice_date"])
                    return result

                cliche = client.cliche(Invoice, postprocess=fix_dates)
        resolvers:
            Default per-field resolvers for
            :meth:`~clichefactory.Cliche.extract_long`.  Keys are top-level
            schema field names, values are callables from
            :mod:`clichefactory.resolvers` or string aliases
            (``"first_non_null"``, ``"concat"``, ``"concat_dedupe_by=<attr>"``,
            etc.).  Resolvers passed to ``extract_long(resolvers=...)`` merge
            over these.  Has no effect on :meth:`~clichefactory.Cliche.extract`.
        """
        from clichefactory.cliche import Cliche

        return Cliche(
            client=self,
            schema=schema,
            name=name,
            parsing=parsing,
            artifact_id=artifact_id,
            config_id=config_id,
            postprocess=postprocess,
            resolvers=resolvers,
        )

    async def to_markdown_async(
        self,
        file: str | bytes,
        *,
        filename: str | None = None,
        file_type: str | None = None,
        parsing: ParsingOptions | None = None,
        conversion_mode: str | None = None,
        include_costs: bool = False,
    ) -> Any:
        if self._mode == "local":
            from clichefactory._local import to_markdown_local

            return await to_markdown_local(
                file=file,
                filename=filename,
                parsing=parsing or self._parsing,
                llm=self._llm,
                ocr_llm=self._ocr_llm,
                include_costs=include_costs,
            )

        # Service path: POST /v1/ocr/to-markdown
        from clichefactory._service import service_to_markdown

        effective_parsing = parsing or self._parsing
        if effective_parsing is not None and (
            effective_parsing.pdf_image_parser is not None
            or effective_parsing.image_parser is not None
        ):
            warnings.warn(
                "pdf_image_parser / image_parser are ignored in service mode: "
                "the platform auto-selects the parser (nice PDFs skip the LLM, "
                "scanned PDFs/images use the platform-default OCR strategy). "
                "Other ParsingOptions (fallback, ocr_engine, lang, ...) still apply. "
                "Use local mode to control the parser directly.",
                UserWarning,
                stacklevel=2,
            )

        api_key = self.require_service_auth()
        scope = self._scope
        project_id = scope.project_id or self._project or "default"
        task_id = scope.task_id or self._task or "default"
        tenant_id = scope.tenant_id or "default"

        if isinstance(file, str) and file.startswith("s3://"):
            raise ValidationError(
                ErrorInfo(
                    code="input.s3_uri_not_allowed",
                    message="Direct S3 URI input is not supported. Pass a local file path instead.",
                )
            )

        from clichefactory._upload import (
            presign_and_upload_bytes,
            presign_and_upload_file,
        )

        if isinstance(file, bytes):
            fname = filename or "document"
            result = await presign_and_upload_bytes(
                base_url=self._base_url,
                api_key=api_key,
                tenant_id=tenant_id,
                project_id=project_id,
                task_id=task_id,
                upload_kind="document",
                filename=fname,
                data=file,
            )
        else:
            result = await presign_and_upload_file(
                base_url=self._base_url,
                api_key=api_key,
                tenant_id=tenant_id,
                project_id=project_id,
                task_id=task_id,
                upload_kind="document",
                file_path=file,
            )
            fname = filename or result.file_uri.rsplit("/", 1)[-1]
        file_uri = result.file_uri
        file_name = fname

        return await service_to_markdown(
            base_url=self._base_url,
            api_key=api_key,
            tenant_id=tenant_id,
            file_uri=file_uri,
            file_name=file_name,
            mode=conversion_mode if conversion_mode in ("fast", "default") else None,
            ocr_llm=self._ocr_llm,
            parsing=parsing or self._parsing,
        )

    def to_markdown(self, *args: Any, **kwargs: Any) -> Any:
        from clichefactory._utils import run_sync

        return run_sync(self.to_markdown_async(*args, **kwargs))

    async def to_markdown_batch_async(
        self,
        files: list[str | bytes],
        *,
        max_concurrency: int = 5,
        **kwargs: Any,
    ) -> list[Any]:
        """Convert multiple files to markdown concurrently.

        Fans out to to_markdown_async() with a concurrency semaphore.
        All kwargs are forwarded to to_markdown_async().
        """
        sem = asyncio.Semaphore(max_concurrency)

        async def _one(f: str | bytes) -> Any:
            async with sem:
                return await self.to_markdown_async(f, **kwargs)

        return list(await asyncio.gather(*[_one(f) for f in files]))

    def to_markdown_batch(self, *args: Any, **kwargs: Any) -> list[Any]:
        from clichefactory._utils import run_sync

        return run_sync(self.to_markdown_batch_async(*args, **kwargs))

    async def balance_async(self) -> Balance:
        """The credit balance of the account this API key belongs to.

        Includes the free extraction pages left and, per extraction mode and
        for to-markdown, how many pages the balance still buys
        (``balance.pages_remaining.extract["fast"].pages``). Service mode only.
        """
        from clichefactory._service import service_balance

        api_key = self.require_service_auth()
        data = await service_balance(base_url=self._base_url, api_key=api_key)
        return Balance.model_validate(data)

    def balance(self) -> Balance:
        from clichefactory._utils import run_sync

        return run_sync(self.balance_async())

    async def configs_async(self) -> list[Config]:
        """The configs saved and published in the web app for this API key's account.

        Newest publish first; revoked configs are left out. Pass a config's
        ``config_id`` to ``extract(..., config_id=...)``. The list has no
        schemas (``config(config_id)`` returns one) and never a model key.
        Service mode only.
        """
        from clichefactory._service import service_list_configs

        api_key = self.require_service_auth()
        data = await service_list_configs(base_url=self._base_url, api_key=api_key)
        return [Config.model_validate(c) for c in data]

    def configs(self) -> list[Config]:
        from clichefactory._utils import run_sync

        return run_sync(self.configs_async())

    async def config_async(self, config_id: str) -> ConfigDetail:
        """One saved config of this API key's account, with its ``json_schema``.

        Raises ``NotFoundError`` (code ``config.not_found``) for an unknown or
        revoked ID, or one from another account. Service mode only.
        """
        from clichefactory._service import service_get_config

        if not isinstance(config_id, str) or not config_id.strip():
            raise ConfigurationError(
                ErrorInfo(
                    code="config.invalid_id",
                    message="config_id must be a non-empty string (cfg-...).",
                    hint="List your configs and their IDs with client.configs().",
                )
            )
        api_key = self.require_service_auth()
        data = await service_get_config(
            base_url=self._base_url, api_key=api_key, config_id=config_id.strip()
        )
        return ConfigDetail.model_validate(data)

    def config(self, config_id: str) -> ConfigDetail:
        from clichefactory._utils import run_sync

        return run_sync(self.config_async(config_id))

    async def draft_model_async(
        self,
        description: str,
        *,
        current_model: ModelDraft | dict[str, Any] | None = None,
        language: str | None = None,
    ) -> ModelDraft:
        """Draft an extraction schema from a plain-language description.

        Say what you want from your documents, in any language::

            draft = client.draft_model(
                "Carrier invoices: number, date, total, and the line items"
            )
            for note in draft.notes:
                print(note.kind, note.message)
            data = client.cliche(draft.json_schema).extract(file="invoice.pdf")

        Read ``draft.notes`` before a large batch: they say what the draft
        assumed and what a schema could not express.

        To change a draft, describe the change and pass the draft back::

            draft = client.draft_model("Also the VAT number", current_model=draft)

        Service mode only. One flat charge per draft (a free page, if any are
        left); a description that cannot become a valid schema raises
        :class:`~clichefactory.errors.ModelDraftError` and is not billed.
        Asking again with the same arguments within 24 hours returns the same
        draft without a second charge. With a BYOK ``model=`` (and its key) on
        the client, the draft runs on that model and is billed at the BYOK rate.

        Parameters
        ----------
        description:
            The fields to extract, in your own words. With ``current_model``,
            the change to make instead. Up to 4000 characters.
        current_model:
            An earlier :class:`~clichefactory.ModelDraft` (or its ``.model``)
            to change rather than start over.
        language:
            Two-letter code for ``summary`` and ``notes``; detected from the
            description when omitted.
        """
        from clichefactory._service import service_model_draft

        api_key = self.require_service_auth()
        if isinstance(current_model, ModelDraft):
            current_model = current_model.model
        data = await service_model_draft(
            base_url=self._base_url,
            api_key=api_key,
            description=description,
            current_model=current_model,
            language=language,
            llm=self._llm,
        )
        return ModelDraft.model_validate(data)

    def draft_model(
        self,
        description: str,
        *,
        current_model: ModelDraft | dict[str, Any] | None = None,
        language: str | None = None,
    ) -> ModelDraft:
        """Synchronous :meth:`draft_model_async`."""
        from clichefactory._utils import run_sync

        return run_sync(
            self.draft_model_async(description, current_model=current_model, language=language)
        )


    # ── Review batches and training ──────────────────────────────────────

    async def create_review_batch_async(
        self,
        files: Sequence[str | os.PathLike[str]] | None = None,
        *,
        file_uris: Sequence[str] | None = None,
        schema: type[BaseModel] | dict[str, Any] | None = None,
        model: ModelDraft | dict[str, Any] | None = None,
        config_id: str | None = None,
        name: str | None = None,
        idempotency_key: str | None = None,
    ) -> ReviewBatch:
        """Send sample documents to be prefilled and reviewed by a person; train on them later.

        A review batch is the first step of customising extraction for your
        documents. The service prefills each document with an extraction
        (billed as extraction), and the person who knows the documents
        confirms or corrects the values at ``review_url``, in a browser, with
        no account. Once enough are reviewed, :meth:`start_training` trains on
        them::

            batch = client.create_review_batch(files=paths, schema=Invoice)
            print(batch.review_url)  # send it to the reviewer

        Send 20 to 50 documents that look like the ones you will extract from
        (at most 100), as local ``files`` (uploaded first) or as ``file_uris``
        from earlier uploads, and exactly one of:

        - ``schema``: a Pydantic model or a JSON Schema dict, as for
          ``client.cliche()``;
        - ``model``: a :class:`~clichefactory.ModelDraft` from
          :meth:`draft_model` (or its ``.model``);
        - ``config_id``: a setup saved in the web app, whose mode and model key
          the prefill uses.

        Returns the batch's ``batch_id``, ``review_url`` and ``status``
        (``"prefilling"``). Read it with :meth:`review_batch` until it is
        ``"ready"``, usually minutes. ``idempotency_key``: a fresh one is made
        per call and reused for the SDK's own retries; pass your own to make a
        retry from your code return the same batch. Service mode only.
        """
        from clichefactory._review_batches import (
            MAX_FILES,
            new_idempotency_key,
            service_create_review_batch,
        )

        body: dict[str, Any] = {}
        sources = [k for k, v in (("schema", schema), ("model", model), ("config_id", config_id)) if v is not None]
        if len(sources) != 1:
            raise ValidationError(
                ErrorInfo(
                    code="review_batch.invalid_request",
                    message=f"Pass exactly one of schema, model and config_id (got {', '.join(sources) or 'none'}).",
                )
            )
        if schema is not None:
            if isinstance(schema, dict):
                body["json_schema"] = schema
            elif isinstance(schema, type) and hasattr(schema, "model_json_schema"):
                body["json_schema"] = schema.model_json_schema()
            else:
                raise ValidationError(
                    ErrorInfo(
                        code="review_batch.invalid_request",
                        message="schema must be a Pydantic model class or a JSON Schema dict.",
                    )
                )
        elif model is not None:
            body["model"] = model.model if isinstance(model, ModelDraft) else model
        else:
            if not isinstance(config_id, str) or not config_id.strip():
                raise ValidationError(
                    ErrorInfo(code="review_batch.invalid_request", message="config_id must be a non-empty string (cfg-...).")
                )
            body["config_id"] = config_id.strip()
        if name is not None:
            body["name"] = name

        if (files is None) == (file_uris is None) or not (files or file_uris):
            raise ValidationError(
                ErrorInfo(
                    code="review_batch.invalid_request",
                    message="Pass the documents as files (local paths) or as file_uris, not both.",
                    hint="20 to 50 documents like the ones you will extract from make a good batch.",
                )
            )
        documents = list(files if files is not None else file_uris)  # type: ignore[arg-type]
        if len(documents) > MAX_FILES:
            raise ValidationError(
                ErrorInfo(
                    code="review_batch.invalid_request",
                    message=f"A review batch takes at most {MAX_FILES} documents, got {len(documents)}.",
                )
            )
        if files is not None and any(str(f).startswith("s3://") for f in documents):
            raise ValidationError(
                ErrorInfo(
                    code="review_batch.invalid_request",
                    message="files takes local paths; pass uploaded documents as file_uris.",
                )
            )

        api_key = self.require_service_auth()
        body["file_uris"] = (
            await self._upload_documents(api_key, documents) if files is not None else documents
        )
        data = await service_create_review_batch(
            base_url=self._base_url,
            api_key=api_key,
            body=body,
            idempotency_key=idempotency_key or new_idempotency_key(),
        )
        return ReviewBatch.model_validate(data)

    def create_review_batch(
        self,
        files: Sequence[str | os.PathLike[str]] | None = None,
        *,
        file_uris: Sequence[str] | None = None,
        schema: type[BaseModel] | dict[str, Any] | None = None,
        model: ModelDraft | dict[str, Any] | None = None,
        config_id: str | None = None,
        name: str | None = None,
        idempotency_key: str | None = None,
    ) -> ReviewBatch:
        """Synchronous :meth:`create_review_batch_async`."""
        from clichefactory._utils import run_sync

        return run_sync(
            self.create_review_batch_async(
                files,
                file_uris=file_uris,
                schema=schema,
                model=model,
                config_id=config_id,
                name=name,
                idempotency_key=idempotency_key,
            )
        )

    async def _upload_documents(self, api_key: str, paths: list[Any], *, max_concurrency: int = 5) -> list[str]:
        """Upload local files through presigned URLs; their ``file_uri``s, in order."""
        from clichefactory._upload import presign_and_upload_file

        scope = self._scope
        sem = asyncio.Semaphore(max_concurrency)

        async def _one(path: Any) -> str:
            async with sem:
                result = await presign_and_upload_file(
                    base_url=self._base_url,
                    api_key=api_key,
                    tenant_id=scope.tenant_id or "default",
                    project_id=scope.project_id or self._project or "default",
                    task_id=scope.task_id or self._task or "default",
                    upload_kind="document",
                    file_path=path,
                )
                return result.file_uri

        return list(await asyncio.gather(*[_one(p) for p in paths]))

    async def review_batch_async(self, batch_id: int) -> ReviewBatch:
        """A review batch: its ``status``, ``review_url`` and ``items`` counted.

        ``items.reviewed`` counts the documents the reviewer saved as complete;
        training needs at least 10 (20 to 50 is better). The reviewer works at
        their own pace, so read this when asked or now and then, not in a
        tight loop. ``review_url`` is always a current link. Raises
        ``NotFoundError`` (``review_batch.not_found``) for another account's
        batch or one made in the web app. Service mode only.
        """
        from clichefactory._review_batches import check_id, service_get_review_batch

        check_id(batch_id, "batch_id")
        api_key = self.require_service_auth()
        data = await service_get_review_batch(base_url=self._base_url, api_key=api_key, batch_id=batch_id)
        return ReviewBatch.model_validate(data)

    def review_batch(self, batch_id: int) -> ReviewBatch:
        """Synchronous :meth:`review_batch_async`."""
        from clichefactory._utils import run_sync

        return run_sync(self.review_batch_async(batch_id))

    async def start_training_async(
        self,
        batch_id: int,
        *,
        llm: TrainingModel | Endpoint | dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> Training:
        """Train a model from a reviewed batch, with your own model key (BYOK).

        ``llm`` is the model to train for and your key for it::

            run = client.start_training(batch.batch_id, llm={
                "provider_model": "openai/gpt-4o-mini",  # openai/, anthropic/ or gemini/
                "api_key": os.environ["OPENAI_API_KEY"],
            })

        Leave it out when the batch was made from a ``config_id`` that has a
        model key. The key is kept, encrypted, in your account's key library,
        and the trained config keeps its own copy, so calls with its
        ``config_id`` run on it. Here it is a ``SecretStr`` and never appears
        in a repr, an error or a log line.

        Returns the run (``status`` ``"queued"``). It takes tens of minutes:
        :meth:`wait_for_training` waits for its ``config_id``. One run at a
        time per batch and one API-started run per account: a second raises
        :class:`~clichefactory.errors.TrainingInProgressError` with the
        running one's ``training_id``. Fewer than 10 reviewed documents raises
        :class:`~clichefactory.errors.NotEnoughReviewedError`.

        Each call starts a new run: it gets a fresh ``idempotency_key``, reused
        for the SDK's own retries. Pass your own to make a retry from your code
        return the same run; after a run has failed, start again with a new
        one. Needs a paid account; a run that succeeds is billed the flat BYOK
        training fee. Service mode only.
        """
        from clichefactory._review_batches import (
            check_id,
            new_idempotency_key,
            service_start_training,
            training_model,
        )

        check_id(batch_id, "batch_id")
        model = training_model(llm)
        api_key = self.require_service_auth()
        data = await service_start_training(
            base_url=self._base_url,
            api_key=api_key,
            batch_id=batch_id,
            llm=model,
            idempotency_key=idempotency_key or new_idempotency_key(),
        )
        return Training.model_validate({"batch_id": batch_id, **data})

    def start_training(
        self,
        batch_id: int,
        *,
        llm: TrainingModel | Endpoint | dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> Training:
        """Synchronous :meth:`start_training_async`."""
        from clichefactory._utils import run_sync

        return run_sync(self.start_training_async(batch_id, llm=llm, idempotency_key=idempotency_key))

    async def training_async(self, batch_id: int, training_id: int) -> Training:
        """A training run: ``status``, ``progress``, ``scores`` and, once published, ``config_id``.

        ``scores.untrained`` and ``scores.trained`` are accuracy from 0 to 1
        on reviewed documents held out from training; rough with a small
        batch. A run that ``succeeded`` is done once ``config_id`` is set:
        pass it to ``extract(config_id=...)``. Service mode only.
        """
        from clichefactory._review_batches import check_id, service_get_training

        check_id(batch_id, "batch_id")
        check_id(training_id, "training_id")
        api_key = self.require_service_auth()
        data = await service_get_training(
            base_url=self._base_url, api_key=api_key, batch_id=batch_id, training_id=training_id
        )
        return Training.model_validate(data)

    def training(self, batch_id: int, training_id: int) -> Training:
        """Synchronous :meth:`training_async`."""
        from clichefactory._utils import run_sync

        return run_sync(self.training_async(batch_id, training_id))

    async def wait_for_training_async(
        self,
        batch_id: int,
        training_id: int,
        *,
        poll_interval: float = 60.0,
        timeout: float | None = None,
        publish_timeout: float = 600.0,
    ) -> Training:
        """Wait until a run is done, and return it with its ``config_id``.

        Reads the run every ``poll_interval`` seconds (runs take tens of
        minutes and can queue behind others, so a minute is plenty). Returns
        once it has succeeded **and** its config is published. Raises
        :class:`~clichefactory.errors.TrainingError` with ``e.training`` set:

        - ``training.failed``: the run failed; the message is why.
        - ``training.not_published``: it succeeded, but the config was still
          not published after ``publish_timeout`` seconds.
        - ``training.wait_timeout``: ``timeout`` seconds passed; the run goes on.
        """
        from clichefactory._review_batches import check_id, wait_for_training

        check_id(batch_id, "batch_id")
        check_id(training_id, "training_id")
        return await wait_for_training(
            lambda: self.training_async(batch_id, training_id),
            poll_interval=poll_interval,
            timeout=timeout,
            publish_timeout=publish_timeout,
        )

    def wait_for_training(
        self,
        batch_id: int,
        training_id: int,
        *,
        poll_interval: float = 60.0,
        timeout: float | None = None,
        publish_timeout: float = 600.0,
    ) -> Training:
        """Synchronous :meth:`wait_for_training_async`."""
        from clichefactory._utils import run_sync

        return run_sync(
            self.wait_for_training_async(
                batch_id,
                training_id,
                poll_interval=poll_interval,
                timeout=timeout,
                publish_timeout=publish_timeout,
            )
        )
