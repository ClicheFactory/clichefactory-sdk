<!--
The first thing an agent does: turn what the user wants into a schema, then extract.
Markup: see clichefactory/agent_docs/README.md.
-->
## Draft a schema, then extract

Use this when the user says what they want from their documents but has no schema.

1. **Draft the data model.** Call {op:draft} with the user's description of the fields as {param:draft.description}, in any language, for example "From transport orders: customer, loading and unloading place and date, goods, weight, agreed price".
::: rest
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/models/draft" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" -H "Content-Type: application/json" \
     -d '{"description": "From transport orders: customer, loading and unloading place and date, goods, weight, agreed price"}' \
     > draft.json
   jq -c .json_schema draft.json > schema.json
   ```
:::
::: python
   ```python
   draft = client.draft_model(
       description="From transport orders: customer, loading and unloading place and date, goods, weight, agreed price"
   )
   ```
:::
2. **Read the notes to the user.** The result has {field:draft.json_schema} (the schema for extraction, unchanged), {field:draft.model} (the same model in the web app's editor format), {field:draft.summary} and {field:draft.notes}. The notes say what the draft assumed and what a schema could not express: tell the user about them before extracting many documents.
3. **Change it if needed.** Call {op:draft} again with the change as {param:draft.description} and the previous {field:draft.model} as {param:draft.current_model}. Each call is independent, so always send the latest model back.
4. **Extract.** Call {op:extract} with the document as {param:extract.file} and the {field:draft.json_schema} as {param:extract.schema}.
::: rest
   The response has the fields in {field:extract.result}, with {field:extract.status} (`success`) and {field:extract.cost} (what the call cost).
:::
::: mcp
   The result is JSON with the schema's fields.
:::
::: rest
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/extract" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" \
     -F "file=@order.pdf" \
     -F "schema=<schema.json"
   ```
:::
::: python
   ```python
   data = client.cliche(draft.json_schema).extract(file="order.pdf")  # a dict with the schema's fields
   ```

   With a Pydantic model instead of a schema dict, `client.cliche(Order).extract(...)` returns an `Order`.
:::

Each draft is one flat charge, and asking again with the same arguments within 24 hours returns the same draft without a second one. A description that cannot become a valid schema is an error and is not billed.
::: rest
That error is a `422` naming the problems.
:::
::: python
That error is a `ModelDraftError` (`draft.invalid`) with the problems in its hint.
:::
