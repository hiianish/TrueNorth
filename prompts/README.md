# Prompts — single place for every LLM prompt

All prompt text lives here (no prompt strings embedded in Python code). Templates use `{{KEY}}` placeholders and are loaded with `common.prompts.load_prompt(...)`.

| Prompt file | Used by | Placeholders | Purpose |
|---|---|---|---|
| `project_a/compile_rules.md` | `project_a/compiled/compile_rules_with_llm.py` | `{{RULE_TEXT}}` | One-time compilation of official rule text into the `CompiledRules` JSON (Implementation C) |
| `project_a/query_time_system.md` | `project_a/llm_query_time/engine.py` (system message) | — | Role instruction for query-time LLM tax calculation |
| `project_a/query_time_user.md` | `project_a/llm_query_time/engine.py` (user message) | `{{FINANCIAL_YEAR}}`, `{{ASSESSMENT_YEAR}}`, `{{RULE_TEXT}}`, `{{INPUT_JSON}}` | Official rule text + structured input + output contract for Implementation B |
| `project_a/parser_system.md` | `project_a/parser/extractor.py` (system message) | — | Role instruction for plain-language extraction |
| `project_a/parser_user.md` | `project_a/parser/extractor.py` (user message) | `{{TEXT}}` | Extraction fields, ambiguity/contradiction/out-of-scope rules, output contract |

`project_b/` prompts (LLM data-quality reviewers) will be added with the data-quality module.

Prompt text tells the model what to do; **output structure is enforced by the Pydantic schemas in `schemas/`** (not by prompt alone).
