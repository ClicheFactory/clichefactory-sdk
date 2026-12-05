---
name: clichefactory-api
description: Extract structured JSON from documents (PDF, scans, images, Word, Excel, CSV, emails with attachments) with the ClicheFactory REST API or Python SDK. Use when writing code that reads data out of documents, or when the user asks to integrate ClicheFactory.
---

# ClicheFactory (REST API and Python SDK)

ClicheFactory turns a document and a JSON Schema into JSON with those fields, validated against the schema. Use it when the code you are writing has to read data out of documents: invoices, orders, IDs, forms, emails with their attachments.

## Pick the surface

- **Python project:** read [python.md](python.md). `pip install clichefactory`.
- **Any other language, or plain HTTP:** read [rest.md](rest.md). Base URL `https://api.clichefactory.com`, every request with the header `X-API-KEY`. The OpenAPI schema at https://api.clichefactory.com/openapi.json describes every endpoint, parameter and field: read it rather than guess a call.
- An assistant that should extract on its own, without code, uses the MCP server instead (`uvx clichefactory-mcp`).

Both files hold the same workflows:

- draft a schema from the user's description, then extract;
- a saved config (`config_id`) for production, so the schema and a trained model change without code changes;
- customise: a person who knows the documents reviews prefilled samples, then a model is trained on them with the user's own key;
- many documents and emails;
- what to do when an extraction fails.

## Before you start

The user needs an API key (`cliche-...`) from the web app: https://clichefactory.com, Settings → API Keys. New accounts get free pages. Read it from the environment (`CLICHEFACTORY_API_KEY`); never write it into code.

<!-- include: reference/schema -->

<!-- include: reference/file-types -->

## Help

The ClicheFactory team also connects extraction to a customer's systems together with their IT: info@clichefactory.com. Docs: https://clichefactory.com/developer/.
