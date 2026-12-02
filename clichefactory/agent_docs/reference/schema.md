<!-- How schemas behave. Every surface states these rules; they are the service's, not a surface's. -->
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
