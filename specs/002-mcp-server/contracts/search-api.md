# Contract: Search (M3)

## GET /v1/search

Token-eligible (read scope is enough). Searches only the caller's applications (FR-022).

Query parameters:

| Name | Type | Rules |
|------|------|-------|
| `q` | string | Required; trimmed length 1–200, else `400 validation_failed` |
| `limit` | integer | 1–10, default 10 (applications returned) |

`200`:

```json
{
  "query": "kafka streaming",
  "modes": ["keyword", "semantic"],
  "semanticSkipped": null,
  "results": [
    {
      "applicationId": "3f1c…",
      "company": "Northwind Logistics",
      "role": "Data Platform Intern",
      "stage": "applied",
      "score": 0.0312,
      "passages": [
        {
          "field": "job_description",
          "start": 412,
          "end": 655,
          "text": "You will build streaming pipelines on Kafka and …",
          "matchedBy": ["keyword", "semantic"]
        }
      ]
    }
  ]
}
```

Rules:

- At most `limit` applications, best first; at most 3 passages each, best first.
- Limits (FR-022a): at most 60 searches per minute per user (`429 rate_limited` beyond that) and at
  most `EMBED_DAILY_LIMIT` chunk embeddings per user per rolling 24 hours (default 2,000). When the
  budget is exhausted, keyword search still answers and `semanticSkipped` is
  `"embedding limit reached"`.
- Applications with text but no chunks yet are indexed on first search (at most 20 per request).
- Every `text` is exactly `source.slice(start, end)` and is at most 300 characters (FR-019).
  `start` and `end` are UTF-16 code units, as JavaScript counts them. A client in another language
  (the evaluation harness is Python) MUST convert before slicing, for example by encoding the source
  as UTF-16-LE and slicing at twice the offsets, so text with emoji still verifies.
- `modes` lists the matchers that ran. Keyword always runs. `semantic` appears only when an
  embedder is configured and answered in time.
- `semanticSkipped` is `null` when semantic ran or is not configured; otherwise a short reason such
  as `"embedding service unavailable"` (edge case: embedder down mid-search).
- Applications with no job description and no notes never appear and cause no error.
- Errors: `400 validation_failed` · `401 unauthorized` · `429 rate_limited`.
