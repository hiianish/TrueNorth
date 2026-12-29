# Project B prompts

Prompts for the Project B LLM review detectors. Shared loader is `common.prompts.load_prompt` (repo-root-relative path).

| File | Purpose |
|---|---|
| `llm_review_system.md` | System prompt: data-quality reviewer role, review-only rules, structured alert contract |
| `llm_review_user.md` | User template: problem type, per-problem guidance, review scope, batch context, rows JSONL |
| `guidance/<problem_type>.md` | One short guidance block per problem type (12 total) |

LLM output is constrained by `project_b/schemas/llm_review.py` (`LLMReviewAnswer`); field descriptions live in the schema, not duplicated as JSON skeletons in the prompt.
