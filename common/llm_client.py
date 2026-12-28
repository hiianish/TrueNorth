"""Provider-agnostic LLM client with token accounting, retries and a pinned model.

Primary provider: Gemini (free tier). GEMINI_API_KEY is read from the repo root .env.
Fallback provider: OpenAI (only if explicitly requested with provider='openai'; needs OPENAI_API_KEY).
"""

from __future__ import annotations

import json
import os
import random
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"


@dataclass
class LLMResponse:
    text: str
    parsed: Any | None
    provider: str
    model: str
    latency_s: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    attempts: int
    raw_usage: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None
    error: str | None = None
    schema_enforced: bool = False
    schema_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(
        self,
        provider: str = "gemini",
        model: str | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 4096,
        max_attempts: int = 6,
        min_interval_s: float = 0.0,
        timeout_ms: int = 45000,
    ):
        self.provider = provider
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.max_attempts = max_attempts
        self.min_interval_s = min_interval_s
        self.timeout_ms = timeout_ms
        self._last_call_ts = 0.0
        if provider == "gemini":
            self.api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            if not self.api_key:
                raise LLMError("GEMINI_API_KEY is not set in environment/.env")
            self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
            from google import genai

            self._genai = genai
            self._client = genai.Client(
                api_key=self.api_key,
                http_options=genai.types.HttpOptions(timeout=timeout_ms),
            )
        elif provider == "openai":
            # Accept the common spelling variants found in user .env files.
            self.api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPEN_AI_KEY")
            if not self.api_key:
                raise LLMError("OPENAI_API_KEY (or OPEN_AI_KEY) is not set; OpenAI is only an optional fallback")
            self.model = model or os.environ.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL
            from openai import OpenAI

            self._client = OpenAI(api_key=self.api_key)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

    def _pace(self) -> None:
        if self.min_interval_s > 0:
            elapsed = time.perf_counter() - self._last_call_ts
            if elapsed < self.min_interval_s:
                time.sleep(self.min_interval_s - elapsed)
        self._last_call_ts = time.perf_counter()

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        json_mode: bool = True,
        response_schema: Any | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        temp = self.temperature if temperature is None else temperature
        max_tokens = self.max_output_tokens if max_output_tokens is None else max_output_tokens
        last_error: Exception | None = None
        t0 = time.perf_counter()
        for attempt in range(1, self.max_attempts + 1):
            self._pace()
            started = time.perf_counter()
            try:
                if self.provider == "gemini":
                    resp = self._generate_gemini(prompt, system, json_mode, response_schema, temp, max_tokens)
                else:
                    resp = self._generate_openai(prompt, system, json_mode, response_schema, temp, max_tokens)
                text, prompt_tokens, completion_tokens, raw_usage, finish_reason = resp
                latency = time.perf_counter() - started
                parsed = None
                schema_enforced = False
                schema_name = None
                if json_mode:
                    parsed = _parse_json_lenient(text)
                if response_schema is not None:
                    if parsed is None:
                        raise ValueError("No JSON object found for structured output validation")
                    schema_enforced = True
                    if isinstance(response_schema, type) and issubclass(response_schema, BaseModel):
                        validated = response_schema.model_validate(parsed)
                        parsed = validated.model_dump(by_alias=True)
                        schema_name = response_schema.__name__
                    else:
                        schema_name = "json_schema_dict"
                return LLMResponse(
                    text=text,
                    parsed=parsed,
                    provider=self.provider,
                    model=self.model,
                    latency_s=round(latency, 4),
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=prompt_tokens + completion_tokens,
                    attempts=attempt,
                    raw_usage=raw_usage,
                    finish_reason=finish_reason,
                    schema_enforced=schema_enforced,
                    schema_name=schema_name,
                )
            except Exception as exc:  # retry on rate limit / transient / JSON issues
                last_error = exc
                msg = str(exc)
                retryable = any(
                    s in msg
                    for s in (
                        "429", "RESOURCE_EXHAUSTED", "500", "502", "503", "504", "UNAVAILABLE",
                        "deadline", "timeout", "Timeout", "overloaded", "disconnected",
                        "RemoteProtocolError", "peer closed", "Connection", "ServerError",
                        "ReadError", "ConnectError", "BrokenPipe", "JSONDecodeError",
                        "No JSON object found", "Malformed JSON", "ValidationError",
                        "validation error",
                    )
                )
                if attempt >= self.max_attempts or not retryable:
                    break
                sleep_for = min(60.0, (2.0 ** (attempt - 1)) + random.uniform(0, 1.0))
                time.sleep(sleep_for)
        raise LLMError(f"LLM call failed after {self.max_attempts} attempts: {type(last_error).__name__}: {last_error}")

    def _generate_gemini(
        self,
        prompt: str,
        system: str | None,
        json_mode: bool,
        response_schema: Any | None,
        temperature: float,
        max_tokens: int,
    ) -> tuple[str, int, int, dict[str, Any], str | None]:
        types = self._genai.types
        contents = prompt if not system else f"{system}\n\n{prompt}"
        config_kwargs: dict[str, Any] = {
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"
        if response_schema is not None:
            config_kwargs["response_schema"] = response_schema
        config = types.GenerateContentConfig(**config_kwargs)
        result = self._client.models.generate_content(model=self.model, contents=contents, config=config)
        text = result.text or ""
        usage = result.usage_metadata
        prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        completion_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        raw_usage = {}
        if usage is not None:
            try:
                raw_usage = usage.model_dump()
            except Exception:
                raw_usage = {"prompt_token_count": prompt_tokens, "candidates_token_count": completion_tokens}
        finish_reason = None
        try:
            finish_reason = str(result.candidates[0].finish_reason) if result.candidates else None
        except Exception:
            finish_reason = None
        if finish_reason and "MAX_TOKENS" in finish_reason and json_mode:
            # Let caller/retry see truncated JSON rather than silently succeeding.
            pass
        return text, prompt_tokens, completion_tokens, raw_usage, finish_reason

    def _generate_openai(
        self,
        prompt: str,
        system: str | None,
        json_mode: bool,
        response_schema: Any | None,
        temperature: float,
        max_tokens: int,
    ) -> tuple[str, int, int, dict[str, Any], str | None]:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        is_pydantic = isinstance(response_schema, type) and issubclass(response_schema, BaseModel)
        if is_pydantic:
            # OpenAI Structured Outputs: provider-enforced strict JSON schema from the Pydantic model.
            kwargs["response_format"] = response_schema
            result = self._client.chat.completions.parse(**kwargs)
            message = result.choices[0].message
            if getattr(message, "refusal", None):
                raise ValueError(f"OpenAI refused structured output: {message.refusal}")
            parsed_obj = getattr(message, "parsed", None)
            if parsed_obj is not None:
                text = parsed_obj.model_dump_json(by_alias=True) if hasattr(parsed_obj, "model_dump_json") else str(parsed_obj)
            else:
                text = message.content or ""
        else:
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            if response_schema is not None:
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "structured_output", "strict": True, "schema": response_schema},
                }
            result = self._client.chat.completions.create(**kwargs)
            text = result.choices[0].message.content or ""
        usage = result.usage
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        raw_usage = usage.model_dump() if usage is not None and hasattr(usage, "model_dump") else {}
        finish_reason = result.choices[0].finish_reason
        return text, prompt_tokens, completion_tokens, raw_usage, finish_reason


def _parse_json_lenient(text: str) -> Any:
    """Parse JSON, tolerating markdown code fences or leading/trailing prose."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
        s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        # find the outermost braces/brackets
        starts = [i for i in (s.find("{"), s.find("[")) if i >= 0]
        if not starts:
            raise ValueError("No JSON object found in LLM response")
        start = min(starts)
        end = max(s.rfind("}"), s.rfind("]"))
        if end <= start:
            raise ValueError("Malformed JSON in LLM response")
        return json.loads(s[start:end + 1])
