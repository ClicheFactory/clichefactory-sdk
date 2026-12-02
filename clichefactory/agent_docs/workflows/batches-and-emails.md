<!-- Many documents at once, and emails with their attachments. -->
## Process many documents, emails included

1. **Check the balance first.** {op:balance} returns {field:balance.pages_remaining}: per extraction mode, how many pages the balance still buys. Free pages ({field:balance.free_extraction_pages_remaining}) are used before credits. An email counts as one page plus the pages of its attachments.
2. **Use one setup for the whole batch**: the same {param:extract.config_id} (or {param:extract.schema}) on every call, so every result has the same fields.
::: rest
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
4. **Files over 50 MB** (up to 500 MB) go to storage first: {op:presign} with the {param:presign.filename}, {param:presign.content_type} and {param:presign.content_length}, `PUT` the bytes to the returned {field:presign.upload_url} with the returned {field:presign.headers}, then send the returned {field:presign.file_uri} to {op:extract} as {param:extract.file_uri} instead of {param:extract.file}.
:::
::: python
3. **Extract them together.** {op:extract_batch} runs the files concurrently ({param:extract_batch.max_concurrency}, default 5) and returns the results in order. Retries after a lost response replay instead of billing twice, without any code of yours. Large files are uploaded for you; for documents over about 100 pages, `cliche.extract_long()` splits them and merges the results.
   ```python
   cliche = client.cliche(config_id="cfg-8e42...")
   results = cliche.extract_batch(files=["inbox/a.eml", "inbox/b.msg"], max_concurrency=5)
   ```
   With {param:extract.include_cost} set to `True`, each item is a `(result, cost)` pair.
:::
::: mcp
3. **Call {op:extract} once per document.** With {param:extract.include_cost} set, each result comes with what it cost.
:::

**Emails** (EML, and Outlook MSG) are read with their attachments: the body, every attached document (PDFs, scans, spreadsheets) and attached emails go into one extraction. So one schema can take the order number from the body and the totals from the attached invoice. MSG and the old Excel XLS are read by the service, not in local mode.
::: rest python
With {param:extract.allow_partial}, a document whose result breaks the schema comes back with its {field:extract.validation_errors} instead of failing the call. It is billed like a success, so route it to a person rather than retrying it.
:::
