"""Load prompt templates from the single top-level prompts/ folder."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"


def load_prompt(relative_path: str, **replacements: object) -> str:
    """Read a prompt template (relative to prompts/) and substitute {{KEY}} placeholders."""
    path = PROMPTS_DIR / relative_path
    text = path.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text
