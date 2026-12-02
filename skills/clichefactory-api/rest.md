<!-- Generated from the agent docs in the clichefactory package (clichefactory/agent_docs); edit those, not this file. Regenerate: uv run python scripts/render_agent_docs.py (clichefactory-sdk) -->

# ClicheFactory over HTTP

Base URL `https://api.clichefactory.com`. Every request carries the header `X-API-KEY: <key>`. The OpenAPI schema, https://api.clichefactory.com/openapi.json, describes every endpoint, parameter and field: read it rather than guess a call. Errors are JSON with a `detail` field.

## Draft a schema, then extract

Use this when the user says what they want from their documents but has no schema.

1. **Draft the data model.** Call `POST /v1/models/draft` with the user's description of the fields as `description`, in any language, for example "From transport orders: customer, loading and unloading place and date, goods, weight, agreed price".
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/models/draft" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" -H "Content-Type: application/json" \
     -d '{"description": "From transport orders: customer, loading and unloading place and date, goods, weight, agreed price"}' \
     > draft.json
   jq -c .json_schema draft.json > schema.json
   ```
2. **Read the notes to the user.** The result has `json_schema` (the schema for extraction, unchanged), `model` (the same model in the web app's editor format), `summary` and `notes`. The notes say what the draft assumed and what a schema could not express: tell the user about them before extracting many documents.
3. **Change it if needed.** Call `POST /v1/models/draft` again with the change as `description` and the previous `model` as `current_model`. Each call is independent, so always send the latest model back.
4. **Extract.** Call `POST /v1/extract` with the document as `file` and the `json_schema` as `schema`.
   The response has the fields in `result`, with `status` (`success`) and `cost` (what the call cost).
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/extract" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" \
     -F "file=@order.pdf" \
     -F "schema=<schema.json"
   ```

Each draft is one flat charge, and asking again with the same arguments within 24 hours returns the same draft without a second one. A description that cannot become a valid schema is an error and is not billed.
That error is a `422` naming the problems.

## Use a saved config in production

A schema written into the code changes only with the code. For production, have the user keep the setup in the web app instead: there they save the model and publish it as a config (Library → Configs), which gives it a `config_id` (`cfg-...`). The config brings the schema, the extraction mode, a model they trained and their own model key, so changing any of these later needs no code change. This is also how a trained model is used.

1. **Find the ID.** If the user mentions a saved setup but not its ID, call `GET /v1/configs`: it lists the configs published for the API key's account, newest first, with each one's `config_id` and `name`. Never the model key.
   ```bash
   curl -s "https://api.clichefactory.com/v1/configs" -H "X-API-KEY: $CLICHEFACTORY_API_KEY"
   ```
2. **See what it extracts.** `GET /v1/configs/{config_id}` with the `config_id` returns that config with its `json_schema`: the fields an extraction with it returns. It is empty when a trained model brings its own schema.
3. **Extract with it.** Call `POST /v1/extract` with `config_id` instead of `schema`.
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/extract" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" \
     -F "file=@order.pdf" \
     -F "config_id=cfg-8e42..."
   ```
4. **Wire the result in.** Map the fields to the target system (ERP, TMS, origination system, database) by the names in the schema. The shape is the same on every call.

Anything passed with the call, such as `schema` or `mode`, overrides the config's value; the config fills the rest. The service always uses the most recently published version, so re-publishing in the web app changes what the next call does. An unknown or revoked ID, or one from another account, is not found; these are not told apart.
That is a `404`.
Configs are service-side, so they do not work in local mode.

## Process many documents, emails included

1. **Check the balance first.** `GET /v1/billing/balance` returns `pages_remaining`: per extraction mode, how many pages the balance still buys. Free pages (`free_extraction_pages_remaining`) are used before credits. An email counts as one page plus the pages of its attachments.
2. **Use one setup for the whole batch**: the same `config_id` (or `schema`) on every call, so every result has the same fields.
3. **Send one call per document**, a few at a time. Give each document its own `Idempotency-Key` header (for example a hash of the file): a retry with the same key within 24 hours returns the first response again instead of running, and billing, a second time. On `429`, wait the `Retry-After` seconds and retry.
   ```bash
   for f in inbox/*.eml; do
     key=$(sha256sum "$f" | cut -d' ' -f1)
     curl -s -X POST "https://api.clichefactory.com/v1/extract" \
       -H "X-API-KEY: $CLICHEFACTORY_API_KEY" \
       -H "Idempotency-Key: $key" \
       -F "file=@$f" -F "config_id=cfg-8e42..." > "out/$(basename "$f").json"
   done
   ```
4. **Files over 50 MB** (up to 500 MB) go to storage first: `POST /v1/uploads/presign` with the `filename`, `content_type` and `content_length`, `PUT` the bytes to the returned `upload_url` with the returned `headers`, then send the returned `file_uri` to `POST /v1/extract` as `file_uri` instead of `file`.

**Emails** (EML, and Outlook MSG) are read with their attachments: the body, every attached document (PDFs, scans, spreadsheets) and attached emails go into one extraction. So one schema can take the order number from the body and the totals from the attached invoice. MSG and the old Excel XLS are read by the service, not in local mode.
With `allow_partial`, a document whose result breaks the schema comes back with its `validation_errors` instead of failing the call. It is billed like a success, so route it to a person rather than retrying it.

## When an extraction fails

- **A validation error** names the field whose value broke the schema (a type, `enum`, `pattern` or a limit). Look at the document as `POST /v1/to-markdown` returns it, then fix the field's type or `description` in the schema and try again. If the schema came from `POST /v1/models/draft`, describe the fix to `POST /v1/models/draft` with `current_model` instead of editing it by hand.
- **The fields are empty or wrong but valid.** Read the document as markdown first: what is not in the markdown cannot be extracted. Add a `description` to the field saying where the value is and in what format. A harder document type may need `mode` `robust` (extract, then verify), or a model the user trains in the web app and passes as a config.
- **`401`**: the `X-API-KEY` header is missing or the key is invalid. The user creates keys in the web app (Settings → API Keys).
- **`403`**: not enough credits (or a resource that is not this account's). Check `GET /v1/billing/balance`; the user tops up in the web app.
- **`422`**: the request is invalid; `detail` says which field. Read the OpenAPI schema rather than guess.
- **`429`**: rate limited. Wait the `Retry-After` seconds and retry with the same `Idempotency-Key`.
