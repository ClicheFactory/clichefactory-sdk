<!-- What to do when a call fails, by kind of failure. -->
## When an extraction fails

- **A validation error** names the field whose value broke the schema (a type, `enum`, `pattern` or a limit). Look at the document as {op:to_markdown} returns it, then fix the field's type or `description` in the schema and try again. If the schema came from {op:draft}, describe the fix to {op:draft} with {param:draft.current_model} instead of editing it by hand.
- **The fields are empty or wrong but valid.** Read the document as markdown first: what is not in the markdown cannot be extracted. Add a `description` to the field saying where the value is and in what format. A harder document type may need {param:extract.extraction_mode} `robust` (extract, then verify), or a model trained on the user's own documents (see customising extraction, above).
::: rest
- **`401`**: the `X-API-KEY` header is missing or the key is invalid. The user creates keys in the web app (Settings → API Keys).
- **`403`**: not enough credits (or a resource that is not this account's). Check {op:balance}; the user tops up in the web app.
- **`422`**: the request is invalid; `detail` says which field. Read the OpenAPI schema rather than guess.
- **`429`**: rate limited. Wait the `Retry-After` seconds and retry with the same `Idempotency-Key`.
:::
::: python
- **`AuthenticationError`**: no API key passed to `factory(api_key=...)`, or an invalid one. The user creates keys in the web app (Settings → API Keys). `clichefactory doctor` shows what is configured.
- **Not enough credits**: check {op:balance}; the user tops up in the web app.
- Transient errors and `429` are retried by the SDK; an error that reaches your code is not one to retry as is. Every error has `info.code` and a `hint`.
:::
::: mcp
- **No API key, or an invalid one**: call {op:doctor}, which shows what is configured. The user sets `CLICHEFACTORY_API_KEY` in the MCP server's environment, or runs `clichefactory configure` once.
- **Not enough credits**: call {op:balance}; the user tops up at clichefactory.com.
:::
