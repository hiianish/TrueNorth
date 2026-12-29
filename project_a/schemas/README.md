# Project A schemas

Pydantic models for Project A: engine input/output models plus every LLM structured-output schema. LLM response schemas are passed to the provider (OpenAI Structured Outputs / Gemini `response_schema`) and re-validated client-side by `common/llm_client.py`. Field descriptions travel with the schema, so prompts do not repeat field-level JSON skeletons.

| File | Classes | Used by | Purpose |
|---|---|---|---|
| `engine.py` | `TaxInput`, `TraceStep`, `RegimeResult`, `TaxResult` | `project_a/engine/*`, `project_a/parser/extractor.py`, tests | Shared structured input / result contract for the deterministic tax engines |
| `compiled_rules.py` | `CompiledRules`, `Slab`, `OldSlabSet`, `DeductionRules`, `RebateRule(s)`, `SurchargeBand(s)`, `CessRule`, `RoundingRule` | `project_a/compiled/compile_rules_with_llm.py` | Structure of the LLM-compiled law rulebook (Implementation C) |
| `query_time.py` | `QueryTimeAnswer`, `RegimeAnswer`, `RegimeCitations` | `project_a/llm_query_time/engine.py` | Structure of one query-time LLM tax answer, including citations for all 11 rupee lines (Implementation B) |
| `parser.py` | `ParserExtraction`, `ExtractedFacts`, `ContradictionItem`, `AmbiguityItem` | `project_a/parser/extractor.py` | Structure of plain-language extraction output (fields, contradictions, ambiguities, out-of-scope flag) |

## How enforcement works

1. Caller passes `response_schema=<PydanticModel>` to `LLMClient.generate(...)`.
2. **OpenAI:** `client.chat.completions.parse(..., response_format=Model)` — strict JSON schema enforced by the API.
3. **Gemini:** `GenerateContentConfig(response_mime_type="application/json", response_schema=Model)`.
4. Client re-validates `parsed` with `Model.model_validate(...)`, converts to a dict (`by_alias=True`), and records `schema_enforced=True` + schema name in response metadata.
5. Validation failure triggers a bounded retry; if it still fails it is recorded as an error — never silently accepted.

**What this guarantees:** valid JSON, required keys, types/enums, field descriptions, no extra prose.
**What it does not guarantee:** correct tax arithmetic or legal reasoning — that is checked by the independent oracle/test suite and human review.

Project B schemas will live in `project_b/schemas/` when that module is added.
