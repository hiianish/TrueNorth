# Schemas — single place for all Pydantic structured-output models

Every LLM response used in measurement is validated by one of these Pydantic models. They are passed to the provider as enforced structured-output schemas (OpenAI Structured Outputs / Gemini `response_schema`) and re-validated client-side by `common/llm_client.py`.

| Schema file | Classes | Used by | Purpose |
|---|---|---|---|
| `project_a/compiled_rules.py` | `CompiledRules`, `Slab`, `OldSlabSet`, `DeductionRules`, `RebateRule(s)`, `SurchargeBand(s)`, `CessRule`, `RoundingRule` | `project_a/compiled/compile_rules_with_llm.py` | Structure of the LLM-compiled law rulebook (Implementation C) |
| `project_a/query_time.py` | `QueryTimeAnswer`, `RegimeAnswer`, `RegimeCitations` | `project_a/llm_query_time/engine.py` | Structure of one query-time LLM tax answer, including citations for all 11 rupee lines (Implementation B) |
| `project_a/parser.py` | `ParserExtraction`, `ExtractedFacts`, `ContradictionItem`, `AmbiguityItem` | `project_a/parser/extractor.py` | Structure of plain-language extraction output (fields, contradictions, ambiguities, out-of-scope flag) |

## How enforcement works

1. Caller passes `response_schema=<PydanticModel>` to `LLMClient.generate(...)`.
2. **OpenAI:** `client.chat.completions.parse(..., response_format=Model)` → strict JSON schema enforced by the API.
3. **Gemini:** `GenerateContentConfig(response_mime_type="application/json", response_schema=Model)`.
4. Client re-validates `parsed` with `Model.model_validate(...)`, converts to a dict (`by_alias=True`), and records `schema_enforced=True` + schema name in response metadata.
5. Validation failure triggers a bounded retry; if it still fails it is recorded as an error — never silently accepted.

**What this guarantees:** valid JSON, required keys, types/enums, no extra prose.
**What it does not guarantee:** correct tax arithmetic or legal reasoning — that is checked by the independent oracle/test suite and human review.

`project_b/` schemas (LLM reviewer outputs) will be added with the data-quality module.
