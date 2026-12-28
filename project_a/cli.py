"""Small CLI for Project A.

Examples:
    python -m project_a.cli calc --engine hand --input '{"financial_year":"FY2024-25","gross_salary":1500000}'
    python -m project_a.cli parse "I am 30, gross salary 12 lakh, 80C 1.5 lakh."
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_a.engine import HandCodedEngine  # noqa: E402
from project_a.engine.compiled_runtime import CompiledRulesEngine  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser(prog="project_a.cli", description="Project A income-tax engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    calc_p = sub.add_parser("calc", help="Calculate tax from a structured JSON input")
    calc_p.add_argument("--engine", choices=["hand", "compiled"], default="hand")
    calc_p.add_argument("--input", help="JSON string or @path/to/file.json")
    calc_p.add_argument("--pretty", action="store_true")

    parse_p = sub.add_parser("parse", help="Parse a plain-language description and calculate if ready")
    parse_p.add_argument("text")
    parse_p.add_argument("--engine", choices=["hand", "compiled"], default="hand")

    args = parser.parse_args(argv)
    if args.command == "calc":
        raw = args.input
        if raw.startswith("@"):
            raw = Path(raw[1:]).read_text(encoding="utf-8")
        data = json.loads(raw)
        if "financial_year" not in data:
            data["financial_year"] = "FY2024-25"
        engine = HandCodedEngine() if args.engine == "hand" else CompiledRulesEngine()
        result = engine.calculate(data)
        print(result.model_dump_json(indent=2 if args.pretty else None))
        return 0
    if args.command == "parse":
        from project_a.parser.extractor import PlainLanguageParser

        parser_obj = PlainLanguageParser()
        parsed = parser_obj.parse(args.text)
        out = {"parse": parsed.to_dict()}
        if parsed.status == "ready" and parsed.structured_input:
            engine = HandCodedEngine() if args.engine == "hand" else CompiledRulesEngine()
            result = engine.calculate(parsed.structured_input)
            out["result"] = {
                "recommended_regime": result.recommended_regime,
                "savings": result.savings,
                "old_total_tax": result.old_regime.total_tax_liability,
                "new_total_tax": result.new_regime.total_tax_liability,
                "reasons": result.reasons,
            }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
