<!-- The schema leaves the code: the user owns the setup in the web app, the code names it. -->
::: rest python
## Use a saved config in production

A schema written into the code changes only with the code. For production, have the user keep the setup in the web app instead: there they save the model and publish it as a config (Library → Configs), which gives it a `config_id` (`cfg-...`). The config brings the schema, the extraction mode, a model they trained and their own model key, so changing any of these later needs no code change. This is also how a trained model is used.
:::
::: mcp
## Use a saved config

The user may keep a setup in the web app: a model saved and published as a config (Library → Configs), with a `config_id` (`cfg-...`). The config brings the schema, the extraction mode, a model they trained and their own model key, so you do not rebuild the schema in the conversation, and what they change there needs nothing here. This is also how a trained model is used from an assistant.
:::

1. **Find the ID.** If the user mentions a saved setup but not its ID, call {op:list_configs}: it lists the configs published for the API key's account, newest first, with each one's `config_id` and `name`. Never the model key.
::: rest
   ```bash
   curl -s "https://api.clichefactory.com/v1/configs" -H "X-API-KEY: $CLICHEFACTORY_API_KEY"
   ```
:::
::: python
   ```python
   for cfg in client.configs():
       print(cfg.config_id, cfg.name, cfg.extraction_mode)
   ```
:::
2. **See what it extracts.** {op:get_config} with the {param:get_config.config_id} returns that config with its {field:get_config.json_schema}: the fields an extraction with it returns. It is empty when a trained model brings its own schema.
3. **Extract with it.** Call {op:extract} with {param:extract.config_id} instead of {param:extract.schema}.
::: rest
   ```bash
   curl -s -X POST "https://api.clichefactory.com/v1/extract" \
     -H "X-API-KEY: $CLICHEFACTORY_API_KEY" \
     -F "file=@order.pdf" \
     -F "config_id=cfg-8e42..."
   ```
:::
::: python
   ```python
   data = client.cliche().extract(file="order.pdf", config_id="cfg-8e42...")  # a dict
   ```

   Keep a Pydantic model in the code and the config supplies the rest: `client.cliche(Order).extract(file="order.pdf", config_id="cfg-8e42...")` returns an `Order`.
:::
::: rest python
4. **Wire the result in.** Map the fields to the target system (ERP, TMS, origination system, database) by the names in the schema. The shape is the same on every call.
:::

Anything passed with the call, such as {param:extract.schema} or {param:extract.extraction_mode}, overrides the config's value; the config fills the rest. The service always uses the most recently published version, so re-publishing in the web app changes what the next call does. An unknown or revoked ID, or one from another account, is not found; these are not told apart.
::: rest
That is a `404`.
:::
::: python
That is a `NotFoundError` (`config.not_found`).
:::
Configs are service-side, so they do not work in local mode.
