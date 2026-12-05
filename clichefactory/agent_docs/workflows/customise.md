<!--
Customising: a person who knows the documents reviews prefilled samples, then a model is trained on them (#25).
The facts here (counts, limits, billing, what happens to the key) are FactoryServer's and Emio's; keep them in step
with the descriptions in FactoryServer's aio_server/review_batches.py.
-->
## Customise extraction for the user's documents

Use this when extraction works but is not accurate enough on the user's documents: the user has seen wrong values on real documents, and fixing the schema (see what to do when an extraction fails) has not been enough. Not as a first step.

The user collects sample documents, a person who knows them checks the values extraction found, and a model is trained on what they confirmed. The result is a `config_id` for production.

1. **Collect 20 to 50 documents** that look like the ones the user will extract from (at most 100). Prefilling them is billed as extraction, one page at a time; training is billed separately. Both need a paid account with credits: check {op:balance} first.
2. **Create a review batch** with the documents as {param:create_review_batch.files} and the schema the user extracts with: {param:create_review_batch.schema}, the drafted {param:create_review_batch.model}, or the saved {param:create_review_batch.config_id}. It returns {field:create_review_batch.batch_id}, {field:create_review_batch.review_url} and {field:create_review_batch.status} `prefilling`.
::: rest
   One `files` part per document (up to 50 MB each). For larger files, send a JSON body with `file_uris` from {op:presign} instead. Send an `Idempotency-Key`: a retry with the same key returns the same batch.
   ```bash
   parts=(); for f in samples/*.pdf; do parts+=(-F "files=@$f"); done
   curl -s -X POST "https://api.clichefactory.com/v1/review-batches" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" -H "Idempotency-Key: $(uuidgen)" \
     "${parts[@]}" -F "json_schema=<schema.json" -F "name=Transport orders" > batch.json
   BATCH_ID=$(jq .batch_id batch.json)
   ```
:::
::: python
   Local files are uploaded first.
   ```python
   from pathlib import Path

   batch = client.create_review_batch(
       files=sorted(Path("samples").glob("*.pdf")), schema=draft.json_schema, name="Transport orders"
   )
   ```
:::
3. **Wait for the prefill.** Read the batch with {op:get_review_batch} until its {field:get_review_batch.status} is `ready`, usually minutes. `failed` comes with an {field:get_review_batch.error}, such as running out of credits. The documents counted in {field:get_review_batch.failed} could not be prefilled; the reviewer can still fill them in.
::: rest
   ```bash
   curl -s "https://api.clichefactory.com/v1/review-batches/$BATCH_ID" -H "X-API-KEY: $CLICHEFACTORY_API_KEY"
   ```
:::
::: python
   ```python
   batch = client.review_batch(batch.batch_id)
   print(batch.status, batch.items)
   ```
:::
4. **Give the review link to the user, for a person.** The link is for someone who knows the documents, not for you. Give {field:create_review_batch.review_url} to the user to forward to them. They open it in a browser, with no account, and confirm or correct each document's values. Never review or "correct" the items yourself, and do not open the link. Anyone with the link can review this batch (and only this one), so it goes only to the reviewer. It is valid for 30 days; reading the batch always returns a current link.

   Tell the user, for the reviewer: a document counts only when they press **Save and complete**. **Save** keeps a draft, which is not counted and not trained on.
5. **Check the progress when the user asks, or after some time**, not in a loop: the reviewer works at their own pace, over hours or days. {field:get_review_batch.reviewed} counts the documents saved as complete, and {field:get_review_batch.corrected} those where the reviewer changed a value: `corrected` out of `reviewed` is roughly how often extraction was wrong. Training needs at least 10 reviewed documents; 20 or more train a better model.
6. **Start training once.** Training tunes extraction for one model of the user's choice, which then runs it with the user's own key.
::: rest
   Send {param:start_training.llm} with {param:start_training.provider_model} (one `"provider/name"`: an `openai/`, `anthropic/` or `gemini/` model) and {param:start_training.api_key}. Leave {param:start_training.llm} out when the batch was made from a `config_id` that has a model key. Send a new `Idempotency-Key`, and the same one again only to retry after a `502`, a `504` or a timeout. After a run has failed, start again with a new key: the old one returns the failed run.
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/review-batches/$BATCH_ID/training" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" -H "Content-Type: application/json" \
     -H "Idempotency-Key: $(uuidgen)" \
     -d '{"llm": {"provider_model": "openai/gpt-4o-mini", "api_key": "'"$OPENAI_API_KEY"'"}}' > training.json
   TRAINING_ID=$(jq .training_id training.json)
   ```
   It answers `202` with {field:start_training.training_id}. A `409` means the batch is already training: `detail.training_id` is that run, so read it instead. A `429` with a `detail.training_id` means the account already has a run started through the API: wait for that one to finish, do not retry at once. A `422` with `detail.reviewed` means too few documents are reviewed yet.
:::
::: python
   Pass {param:start_training.llm} with the `provider_model` (one `"provider/name"`: an `openai/`, `anthropic/` or `gemini/` model) and the `api_key`, read from the environment. Leave it out when the batch was made from a `config_id` that has a model key. The key stays a `SecretStr`: it is never in a repr, an error or a log line.
   ```python
   import os

   run = client.start_training(
       batch.batch_id,
       llm={"provider_model": "openai/gpt-4o-mini", "api_key": os.environ["OPENAI_API_KEY"]},
   )
   ```
   The batch already training raises `TrainingInProgressError` (`training.batch_busy`) with the running one's `training_id`: read that run instead. The account already having a run started through the API raises it too (`training.account_busy`): wait for that one to finish, do not retry at once. Too few reviewed documents raises `NotEnoughReviewedError` with `reviewed` and `required`.
:::
::: mcp
   Call {op:start_training} with the {param:start_training.batch_id} and the {param:start_training.provider_model} (one `"provider/name"`: an `openai/`, `anthropic/` or `gemini/` model). The user's model key is read from the MCP server's environment (`CLICHEFACTORY_LLM_API_KEY`). Never ask the user to paste a key into the conversation; if it is not set, tell them to set it where the MCP server runs. A batch made from a `config_id` with a model key needs neither.

   If the batch is already training, or the account already has a run started through the API, the answer names that run: read it instead, and wait for it to finish rather than starting again. Too few reviewed documents is refused with the count.
:::

   One run per batch at a time, and one run started through the API per account at a time (runs started in the web app do not count). The key is saved, encrypted, in the user's key library in the web app (shown as "API: OpenAI …a1b2"; the same key sent again reuses that entry), and the trained `config_id` keeps its own encrypted copy. So deleting the library entry does not stop the `config_id` using the key: to stop it, the user unpublishes the config in the web app, or publishes it again with another key. A run that succeeds is billed a flat training fee from the balance, and the model calls go to the user's own provider key.
7. **Wait for the run.** Training takes tens of minutes, and longer when it has to queue behind others (`queued`). Read it with {op:get_training} about once a minute, no more often; {field:get_training.percent} is for showing progress. It is done when it has `failed` ({field:get_training.error} says why: fix the cause and start again) or has `succeeded` **and** has a {field:get_training.config_id}. Publishing the trained config can lag the run: until it is published, the run reads `succeeded` with no {field:get_training.config_id} and an {field:get_training.error}, and each read retries the publish.
::: rest
   ```bash
   curl -s "https://api.clichefactory.com/v1/review-batches/$BATCH_ID/training/$TRAINING_ID" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY"
   ```
:::
::: python
   {op:wait_for_training} does that, and returns the run once its config is published (it raises `TrainingError` if the run fails):
   ```python
   run = client.wait_for_training(batch.batch_id, run.training_id)
   print(run.scores.untrained, run.scores.trained, run.config_id)
   ```
:::
8. **Report the scores honestly.** {field:get_training.untrained} and {field:get_training.trained} are the accuracy, from 0 to 1, before and after training, on reviewed documents held out from it. With 20 to 50 documents only a few are held out, so both are rough. Training on fewer than 75 documents is light, so do not promise a large gain: a small gain, or none, is a real outcome, and say so.
9. **Use the trained setup.** Pass the {field:get_training.config_id} to {op:extract} as {param:extract.config_id} in place of a schema, and continue as for a saved config.
