<!-- Generated from the agent docs in the clichefactory package (clichefactory/agent_docs); edit those, not this file. Regenerate: uv run python scripts/render_agent_docs.py (clichefactory-sdk) -->

# ClicheFactory from Python

```bash
pip install clichefactory
```

```python
import os
from clichefactory import factory

client = factory(api_key=os.environ["CLICHEFACTORY_API_KEY"])
```

Every method has an async twin (`extract_async`, `draft_model_async`, ...). Errors are `clichefactory.errors.ClicheFactoryError` subclasses with `info.code` and `info.hint`. The same calls are on the command line: `clichefactory draft`, `clichefactory extract`, `clichefactory configs`, `clichefactory balance`.

## Draft a schema, then extract

Use this when the user says what they want from their documents but has no schema.

1. **Draft the data model.** Call `client.draft_model()` with the user's description of the fields as `description`, in any language, for example "From transport orders: customer, loading and unloading place and date, goods, weight, agreed price".
   ```python
   draft = client.draft_model(
       description="From transport orders: customer, loading and unloading place and date, goods, weight, agreed price"
   )
   ```
2. **Read the notes to the user.** The result has `json_schema` (the schema for extraction, unchanged), `model` (the same model in the web app's editor format), `summary` and `notes`. The notes say what the draft assumed and what a schema could not express: tell the user about them before extracting many documents.
3. **Change it if needed.** Call `client.draft_model()` again with the change as `description` and the previous `model` as `current_model`. Each call is independent, so always send the latest model back.
4. **Extract.** Call `cliche.extract()` with the document as `file` and the `json_schema` as `schema`.
   ```python
   data = client.cliche(draft.json_schema).extract(file="order.pdf")  # a dict with the schema's fields
   ```

   With a Pydantic model instead of a schema dict, `client.cliche(Order).extract(...)` returns an `Order`.

Each draft is one flat charge, and asking again with the same arguments within 24 hours returns the same draft without a second one. A description that cannot become a valid schema is an error and is not billed.
That error is a `ModelDraftError` (`draft.invalid`) with the problems in its hint.

## Use a saved config in production

A schema written into the code changes only with the code. For production, have the user keep the setup in the web app instead: there they save the model and publish it as a config (Library → Configs), which gives it a `config_id` (`cfg-...`). The config brings the schema, the extraction mode, a model they trained and their own model key, so changing any of these later needs no code change. This is also how a trained model is used.

1. **Find the ID.** If the user mentions a saved setup but not its ID, call `client.configs()`: it lists the configs published for the API key's account, newest first, with each one's `config_id` and `name`. Never the model key.
   ```python
   for cfg in client.configs():
       print(cfg.config_id, cfg.name, cfg.extraction_mode)
   ```
2. **See what it extracts.** `client.config()` with the `config_id` returns that config with its `json_schema`: the fields an extraction with it returns. It is empty when a trained model brings its own schema.
3. **Extract with it.** Call `cliche.extract()` with `config_id` instead of `schema`.
   ```python
   data = client.cliche().extract(file="order.pdf", config_id="cfg-8e42...")  # a dict
   ```

   Keep a Pydantic model in the code and the config supplies the rest: `client.cliche(Order).extract(file="order.pdf", config_id="cfg-8e42...")` returns an `Order`.
4. **Wire the result in.** Map the fields to the target system (ERP, TMS, origination system, database) by the names in the schema. The shape is the same on every call.

Anything passed with the call, such as `schema` or `mode`, overrides the config's value; the config fills the rest. The service always uses the most recently published version, so re-publishing in the web app changes what the next call does. An unknown or revoked ID, or one from another account, is not found; these are not told apart.
That is a `NotFoundError` (`config.not_found`).
Configs are service-side, so they do not work in local mode.

## Customise extraction for the user's documents

Use this when extraction works but is not accurate enough on the user's documents: the user has seen wrong values on real documents, and fixing the schema (see what to do when an extraction fails) has not been enough. Not as a first step.

The user collects sample documents, a person who knows them checks the values extraction found, and a model is trained on what they confirmed. The result is a `config_id` for production.

1. **Collect 20 to 50 documents** that look like the ones the user will extract from (at most 100). Prefilling them is billed as extraction, one page at a time; training is billed separately. Both need a paid account with credits: check `client.balance()` first.
2. **Create a review batch** with the documents as `files` and the schema the user extracts with: `schema`, the drafted `model`, or the saved `config_id`. It returns `batch_id`, `review_url` and `status` `prefilling`.
   Local files are uploaded first.
   ```python
   from pathlib import Path

   batch = client.create_review_batch(
       files=sorted(Path("samples").glob("*.pdf")), schema=draft.json_schema, name="Transport orders"
   )
   ```
3. **Wait for the prefill.** Read the batch with `client.review_batch()` until its `status` is `ready`, usually minutes. `failed` comes with an `error`, such as running out of credits. The documents counted in `items.failed` could not be prefilled; the reviewer can still fill them in.
   ```python
   batch = client.review_batch(batch.batch_id)
   print(batch.status, batch.items)
   ```
4. **Give the review link to the user, for a person.** The link is for someone who knows the documents, not for you. Give `review_url` to the user to forward to them. They open it in a browser, with no account, and confirm or correct each document's values. Never review or "correct" the items yourself, and do not open the link. Anyone with the link can review this batch (and only this one), so it goes only to the reviewer. It is valid for 30 days; reading the batch always returns a current link.

   Tell the user, for the reviewer: a document counts only when they press **Save and complete**. **Save** keeps a draft, which is not counted and not trained on.
5. **Check the progress when the user asks, or after some time**, not in a loop: the reviewer works at their own pace, over hours or days. `items.reviewed` counts the documents saved as complete, and `items.corrected` those where the reviewer changed a value: `corrected` out of `reviewed` is roughly how often extraction was wrong. Training needs at least 10 reviewed documents; 20 or more train a better model.
6. **Start training once.** Training tunes extraction for one model of the user's choice, which then runs it with the user's own key.
   Pass `llm` with the `provider_model` (one `"provider/name"`: an `openai/`, `anthropic/` or `gemini/` model) and the `api_key`, read from the environment. Leave it out when the batch was made from a `config_id` that has a model key. The key stays a `SecretStr`: it is never in a repr, an error or a log line.
   ```python
   import os

   run = client.start_training(
       batch.batch_id,
       llm={"provider_model": "openai/gpt-4o-mini", "api_key": os.environ["OPENAI_API_KEY"]},
   )
   ```
   The batch already training raises `TrainingInProgressError` (`training.batch_busy`) with the running one's `training_id`: read that run instead. The account already having a run started through the API raises it too (`training.account_busy`): wait for that one to finish, do not retry at once. Too few reviewed documents raises `NotEnoughReviewedError` with `reviewed` and `required`.

   One run per batch at a time, and one run started through the API per account at a time (runs started in the web app do not count). The key is saved, encrypted, in the user's key library in the web app (shown as "API: OpenAI …a1b2"; the same key sent again reuses that entry), and the trained `config_id` keeps its own encrypted copy. So deleting the library entry does not stop the `config_id` using the key: to stop it, the user unpublishes the config in the web app, or publishes it again with another key. A run that succeeds is billed a flat training fee from the balance, and the model calls go to the user's own provider key.
7. **Wait for the run.** Training takes tens of minutes, and longer when it has to queue behind others (`queued`). Read it with `client.training()` about once a minute, no more often; `progress.percent` is for showing progress. It is done when it has `failed` (`error` says why: fix the cause and start again) or has `succeeded` **and** has a `config_id`. Publishing the trained config can lag the run: until it is published, the run reads `succeeded` with no `config_id` and an `error`, and each read retries the publish.
   `client.wait_for_training()` does that, and returns the run once its config is published (it raises `TrainingError` if the run fails):
   ```python
   run = client.wait_for_training(batch.batch_id, run.training_id)
   print(run.scores.untrained, run.scores.trained, run.config_id)
   ```
8. **Report the scores honestly.** `scores.untrained` and `scores.trained` are the accuracy, from 0 to 1, before and after training, on reviewed documents held out from it. With 20 to 50 documents only a few are held out, so both are rough. Training on fewer than 75 documents is light, so do not promise a large gain: a small gain, or none, is a real outcome, and say so.
9. **Use the trained setup.** Pass the `config_id` to `cliche.extract()` as `config_id` in place of a schema, and continue as for a saved config.

## Process many documents, emails included

1. **Check the balance first.** `client.balance()` returns `pages_remaining`: per extraction mode, how many pages the balance still buys. Free pages (`free_extraction_pages_remaining`) are used before credits. An email counts as one page plus the pages of its attachments.
2. **Use one setup for the whole batch**: the same `config_id` (or `schema`) on every call, so every result has the same fields.
3. **Extract them together.** `cliche.extract_batch()` runs the files concurrently (`max_concurrency`, default 5) and returns the results in order. Retries after a lost response replay instead of billing twice, without any code of yours. Large files are uploaded for you; for documents over about 100 pages, `cliche.extract_long()` splits them and merges the results.
   ```python
   cliche = client.cliche(config_id="cfg-8e42...")
   results = cliche.extract_batch(files=["inbox/a.eml", "inbox/b.msg"], max_concurrency=5)
   ```
   With `return_cost` set to `True`, each item is a `(result, cost)` pair.

**Emails** (EML, and Outlook MSG) are read with their attachments: the body, every attached document (PDFs, scans, spreadsheets) and attached emails go into one extraction. So one schema can take the order number from the body and the totals from the attached invoice. MSG and the old Excel XLS are read by the service, not in local mode.
With `allow_partial`, a document whose result breaks the schema comes back with its `validation_errors` instead of failing the call. It is billed like a success, so route it to a person rather than retrying it.

## When an extraction fails

- **A validation error** names the field whose value broke the schema (a type, `enum`, `pattern` or a limit). Look at the document as `client.to_markdown()` returns it, then fix the field's type or `description` in the schema and try again. If the schema came from `client.draft_model()`, describe the fix to `client.draft_model()` with `current_model` instead of editing it by hand.
- **The fields are empty or wrong but valid.** Read the document as markdown first: what is not in the markdown cannot be extracted. Add a `description` to the field saying where the value is and in what format. A harder document type may need `mode` `robust` (extract, then verify), or a model trained on the user's own documents (see customising extraction, above).
- **`AuthenticationError`**: no API key passed to `factory(api_key=...)`, or an invalid one. The user creates keys in the web app (Settings → API Keys). `clichefactory doctor` shows what is configured.
- **Not enough credits**: check `client.balance()`; the user tops up in the web app.
- Transient errors and `429` are retried by the SDK; an error that reaches your code is not one to retry as is. Every error has `info.code` and a `hint`.
