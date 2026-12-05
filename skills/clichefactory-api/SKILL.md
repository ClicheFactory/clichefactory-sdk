---
name: clichefactory-api
description: Extract structured JSON from documents (PDF, scans, images, Word, Excel, CSV, emails with attachments) with the ClicheFactory REST API or Python SDK. Use when writing code that reads data out of documents, or when the user asks to integrate ClicheFactory.
---
<!-- Generated from the agent docs in the clichefactory package (clichefactory/agent_docs); edit those, not this file. Regenerate: uv run python scripts/render_agent_docs.py (clichefactory-sdk) -->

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

## Schemas

Schemas are standard JSON Schema: an object with `properties`, optionally `required`, and a `description` per field. The model reads the descriptions, so use them for anything ambiguous: date formats, units, currencies, which of two similar values is meant.

- A yes/no question is `"type": "boolean"`. It comes back as `true` or `false`, never as "yes" or "no".
- When the answer is one of a few fixed options (a document type, a status), use `"type": "string"` with `"enum": [...]`. Only those values are accepted.
- `pattern` (a regular expression; anchor it with `^…$` to match the whole value), `minLength` / `maxLength` and `minimum` / `maximum` are checked. A value that breaks one, or an `enum`, is a validation error naming the field.
- A table is an array of objects.
- Fields left out of `required` may come back `null`.

```json
{
  "type": "object",
  "properties": {
    "invoice_number": {"type": "string"},
    "date": {"type": "string", "description": "Invoice date, YYYY-MM-DD"},
    "document_type": {"type": "string", "enum": ["invoice", "credit_note", "other"]},
    "is_paid": {"type": "boolean", "description": "True if the invoice is marked as paid"},
    "line_items": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "description": {"type": "string"},
          "quantity": {"type": "number"},
          "total": {"type": "number"}
        }
      }
    },
    "total_amount": {"type": "number"}
  },
  "required": ["invoice_number", "document_type"]
}
```

## Supported files

PDF (with a text layer or scanned), images (PNG, JPG, WebP, GIF, BMP), Word (DOCX, DOC, ODT), Excel (XLSX, and XLS from Excel 97-2003), CSV, emails (EML, and Outlook MSG) with their attachments, TXT and MD. XLS and MSG are read by the service only, not in local mode.

## Help

The ClicheFactory team also connects extraction to a customer's systems together with their IT: info@clichefactory.com. Docs: https://clichefactory.com/developer/.
