"""Load prompt templates shared by project modules."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_prompt(relative_path: str, **replacements: object) -> str:
    """Read a prompt template relative to the repository root and substitute {{KEY}} placeholders."""
    path = ROOT / relative_path
    text = path.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text
