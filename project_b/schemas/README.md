# Project B schemas

| File | Classes | Used by | Purpose |
|---|---|---|---|
| `llm_review.py` | `LLMReviewAnswer`, `LLMAlert` | `project_b/llm_review.py`, Project B LLM review evaluation | Structured JSON output for one problem type on one batch/review panel |

Field descriptions are part of the provider-enforced JSON schema (OpenAI Structured Outputs / Gemini `response_schema`), so the prompt templates do not duplicate a JSON skeleton.
