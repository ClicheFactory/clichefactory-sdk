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

## Customise extraction for the user's documents

Use this when extraction works but is not accurate enough on the user's documents: the user has seen wrong values on real documents, and fixing the schema (see what to do when an extraction fails) has not been enough. Not as a first step.

The user collects sample documents, a person who knows them checks the values extraction found, and a model is trained on what they confirmed. The result is a `config_id` for production.

1. **Collect 20 to 50 documents** that look like the ones the user will extract from (at most 100). Prefilling them is billed as extraction, one page at a time; training is billed separately. Both need a paid account with credits: check `GET /v1/billing/balance` first.
2. **Create a review batch** with the documents as `files` and the schema the user extracts with: `json_schema`, the drafted `model`, or the saved `config_id`. It returns `batch_id`, `review_url` and `status` `prefilling`.
   One `files` part per document (up to 50 MB each). For larger files, send a JSON body with `file_uris` from `POST /v1/uploads/presign` instead. Send an `Idempotency-Key`: a retry with the same key returns the same batch.
   ```bash
   parts=(); for f in samples/*.pdf; do parts+=(-F "files=@$f"); done
   curl -s -X POST "https://api.clichefactory.com/v1/review-batches" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" -H "Idempotency-Key: $(uuidgen)" \
     "${parts[@]}" -F "json_schema=<schema.json" -F "name=Transport orders" > batch.json
   BATCH_ID=$(jq .batch_id batch.json)
   ```
3. **Wait for the prefill.** Read the batch with `GET /v1/review-batches/{batch_id}` until its `status` is `ready`, usually minutes. `failed` comes with an `error`, such as running out of credits. The documents counted in `items.failed` could not be prefilled; the reviewer can still fill them in.
   ```bash
   curl -s "https://api.clichefactory.com/v1/review-batches/$BATCH_ID" -H "X-API-KEY: $CLICHEFACTORY_API_KEY"
   ```
4. **Give the review link to the user, for a person.** The link is for someone who knows the documents, not for you. Give `review_url` to the user to forward to them. They open it in a browser, with no account, and confirm or correct each document's values. Never review or "correct" the items yourself, and do not open the link. Anyone with the link can review this batch (and only this one), so it goes only to the reviewer. It is valid for 30 days; reading the batch always returns a current link.

   Tell the user, for the reviewer: a document counts only when they press **Save and complete**. **Save** keeps a draft, which is not counted and not trained on.
5. **Check the progress when the user asks, or after some time**, not in a loop: the reviewer works at their own pace, over hours or days. `items.reviewed` counts the documents saved as complete, and `items.corrected` those where the reviewer changed a value: `corrected` out of `reviewed` is roughly how often extraction was wrong. Training needs at least 10 reviewed documents; 20 or more train a better model.
6. **Start training once.** Training tunes extraction for one model of the user's choice, which then runs it with the user's own key.
   Send `llm` with `llm.provider_model` (one `"provider/name"`: an `openai/`, `anthropic/` or `gemini/` model) and `llm.api_key`. Leave `llm` out when the batch was made from a `config_id` that has a model key. Send a new `Idempotency-Key`, and the same one again only to retry after a `502`, a `504` or a timeout. After a run has failed, start again with a new key: the old one returns the failed run.
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/review-batches/$BATCH_ID/training" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" -H "Content-Type: application/json" \
     -H "Idempotency-Key: $(uuidgen)" \
     -d '{"llm": {"provider_model": "openai/gpt-4o-mini", "api_key": "'"$OPENAI_API_KEY"'"}}' > training.json
   TRAINING_ID=$(jq .training_id training.json)
   ```
   It answers `202` with `training_id`. A `409` means the batch is already training: `detail.training_id` is that run, so read it instead. A `429` with a `detail.training_id` means the account already has a run started through the API: wait for that one to finish, do not retry at once. A `422` with `detail.reviewed` means too few documents are reviewed yet.

   One run per batch at a time, and one run started through the API per account at a time (runs started in the web app do not count). The key is saved, encrypted, in the user's key library in the web app (shown as "API: OpenAI …a1b2"; the same key sent again reuses that entry), and the trained `config_id` keeps its own encrypted copy. So deleting the library entry does not stop the `config_id` using the key: to stop it, the user unpublishes the config in the web app, or publishes it again with another key. A run that succeeds is billed a flat training fee from the balance, and the model calls go to the user's own provider key.
7. **Wait for the run.** Training takes tens of minutes, and longer when it has to queue behind others (`queued`). Read it with `GET /v1/review-batches/{batch_id}/training/{training_id}` about once a minute, no more often; `progress.percent` is for showing progress. It is done when it has `failed` (`error` says why: fix the cause and start again) or has `succeeded` **and** has a `config_id`. Publishing the trained config can lag the run: until it is published, the run reads `succeeded` with no `config_id` and an `error`, and each read retries the publish.
   ```bash
   curl -s "https://api.clichefactory.com/v1/review-batches/$BATCH_ID/training/$TRAINING_ID" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY"
   ```
8. **Report the scores honestly.** `scores.untrained` and `scores.trained` are the accuracy, from 0 to 1, before and after training, on reviewed documents held out from it. With 20 to 50 documents only a few are held out, so both are rough. Training on fewer than 75 documents is light, so do not promise a large gain: a small gain, or none, is a real outcome, and say so.
9. **Use the trained setup.** Pass the `config_id` to `POST /v1/extract` as `config_id` in place of a schema, and continue as for a saved config.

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
- **The fields are empty or wrong but valid.** Read the document as markdown first: what is not in the markdown cannot be extracted. Add a `description` to the field saying where the value is and in what format. A harder document type may need `mode` `robust` (extract, then verify), or a model trained on the user's own documents (see customising extraction, above).
- **`401`**: the `X-API-KEY` header is missing or the key is invalid. The user creates keys in the web app (Settings → API Keys).
- **`403`**: not enough credits (or a resource that is not this account's). Check `GET /v1/billing/balance`; the user tops up in the web app.
- **`422`**: the request is invalid; `detail` says which field. Read the OpenAPI schema rather than guess.
- **`429`**: rate limited. Wait the `Retry-After` seconds and retry with the same `Idempotency-Key`.
