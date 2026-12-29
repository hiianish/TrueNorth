# Project A prompts

All LLM prompt text for the income-tax engine lives here (no prompt strings embedded in Python code). Templates use `{{KEY}}` placeholders and are loaded with `common.prompts.load_prompt(...)` using a repo-root-relative path.

Prompts are written as short, clearly sectioned context blocks (`<role>`, `<task>`, `<constraints>`, `<output_contract>`) following Anthropic's context-engineering guidance: minimal high-signal instructions, output shape enforced by Pydantic schemas rather than duplicated JSON skeletons in the prompt.

| Prompt file | Used by | Placeholders | Purpose |
|---|---|---|---|
| `compile_rules_system.md` | `project_a/compiled/compile_rules_with_llm.py` (system message) | — | Role, unit and clause rules for one-time rule compilation into `CompiledRules` |
| `compile_rules_user.md` | `project_a/compiled/compile_rules_with_llm.py` (user message) | `{{RULE_TEXT}}` | Official rule text to compile |
| `query_time_system.md` | `project_a/llm_query_time/engine.py` (system message) | — | Role and constraints for query-time tax calculation (benchmark arm) |
| `query_time_user.md` | `project_a/llm_query_time/engine.py` (user message) | `{{FINANCIAL_YEAR}}`, `{{ASSESSMENT_YEAR}}`, `{{RULE_TEXT}}`, `{{INPUT_JSON}}` | Official rule text + structured input |
| `parser_system.md` | `project_a/parser/extractor.py` (system message) | — | Role, extraction scope, field guidance and ambiguity/contradiction policy |
| `parser_user.md` | `project_a/parser/extractor.py` (user message) | `{{TEXT}}` | User's plain-language description |

Project B prompts will live in `project_b/prompts/` when that module is added.
