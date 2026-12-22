"""Model transport, journal and small utilities for the controller.

This is a deliberately small port of ``backup/NovOurs/novours/core.py``:
no hidden retries, no provider fallbacks and no benchmark imports.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

try:  # optional; used only for exact equal-length summaries
    import tiktoken

    _ENCODER = tiktoken.get_encoding("cl100k_base")
except Exception:  # pragma: no cover - environment without tiktoken
    _ENCODER = None


def dump(path: str | Path, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n")
    temp.replace(path)


def digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def count_tokens(text: str) -> int:
    if _ENCODER is not None:
        return len(_ENCODER.encode(text))
    # Conservative fallback: ~4 characters per token for mixed Chinese/English.
    return max(1, (len(text) + 3) // 4)


def truncate_to_tokens(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if _ENCODER is not None:
        tokens = _ENCODER.encode(text)
        if len(tokens) <= limit:
            return text
        return _ENCODER.decode(tokens[:limit])
    # Without a tokenizer, binary-search characters using count_tokens.
    if count_tokens(text) <= limit:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count_tokens(text[:mid]) <= limit:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo]


class Journal:
    """Thread-safe append-only JSONL journal."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    def add(self, kind: str, **fields: Any) -> None:
        record = {"kind": kind, "time": time.time(), **fields}
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self.lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def failure_kind(detail: Any) -> str:
    text = str(detail).casefold()
    for kind, markers in (
        ("context_overflow", ("exceeds the available context", "context_length_exceeded")),
        ("chat_template", ("jinja exception", "system message must be at the beginning")),
        ("tool_choice", ("invalid tool_choice", "forced tool_choice")),
        ("transport", ("fetch failed", "connection refused", "timed out")),
        ("output_truncated", ("truncated at token limit",)),
    ):
        if any(marker in text for marker in markers):
            return kind
    return "other"


def normalize_response_format(payload: dict[str, Any], config: dict[str, Any]) -> None:
    """Express JSON-object output using the schema format required by LM Studio."""
    if config.get("json_object_as_schema") and payload.get("response_format") == {"type": "json_object"}:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "response",
                "schema": {"type": "object", "additionalProperties": True},
            },
        }


def normalize_tool_choice(payload: dict[str, Any], config: dict[str, Any]) -> None:
    """LM Studio only accepts string tool_choice values, not forced-call objects."""
    choice = payload.get("tool_choice")
    if not config.get("tool_choice_as_required") or not isinstance(choice, dict):
        return
    function = choice.get("function")
    target = function.get("name") if isinstance(function, dict) else None
    if choice.get("type") != "function" or not isinstance(target, str) or not target:
        raise ValueError("unsupported forced tool_choice")
    matches = [t for t in payload.get("tools") or [] if isinstance(t, dict)
               and t.get("type") == "function" and isinstance(t.get("function"), dict)
               and t["function"].get("name") == target]
    if len(matches) != 1:
        raise ValueError("forced tool_choice must match exactly one offered tool")
    payload["tools"] = matches
    payload["tool_choice"] = "required"


def normalize_messages(payload: dict[str, Any], config: dict[str, Any]) -> None:
    """Local Qwen templates reject a missing user turn or a late system turn.

    Native harnesses sometimes send only tool/assistant messages for an
    internal consolidation step. This shim keeps the request renderable; it
    does not change benchmark data or scores.
    """
    if not config.get("strict_chat_template"):
        return
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        return
    system_indexes = [i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "system"]
    if system_indexes and system_indexes != [0]:
        system = [messages[i] for i in system_indexes]
        rest = [m for i, m in enumerate(messages) if i not in set(system_indexes)]
        merged = dict(system[0])
        merged["content"] = "\n".join(str(m.get("content") or "") for m in system)
        messages[:] = [merged, *rest]
    if not any(isinstance(m, dict) and m.get("role") == "user" for m in messages):
        messages.append({"role": "user", "content": "Continue the task."})


class Model:
    """OpenAI-compatible chat transport with explicit usage accounting.

    The controller's actor calls go through the audited gateway. Worker-side
    native user/judge calls can also be pointed at the gateway by config.
    """

    def __init__(
        self,
        config: dict[str, Any],
        journal: Journal | None = None,
        role: str = "actor",
        *,
        stage: str = "decide",
    ):
        self.config = dict(config)
        self.journal = journal
        self.role = role
        self.stage = stage
        self.calls = 0
        self.tokens = 0
        self.lock = threading.Lock()

    @property
    def name(self) -> str:
        return str(self.config.get("model") or "")

    def _credential(self) -> str:
        key_env = self.config.get("key_env")
        if key_env:
            value = os.environ.get(key_env)
            if not value:
                raise RuntimeError(f"missing credential environment variable {key_env}")
            return value
        return str(self.config.get("api_key") or "EMPTY")

    def request(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        response_format: dict[str, Any] | None = None,
        **overrides: Any,
    ) -> dict[str, Any]:
        max_calls = int(self.config.get("max_calls", 10000))
        with self.lock:
            if self.calls >= max_calls:
                raise RuntimeError(f"{self.role}: model call budget exhausted ({max_calls})")
            self.calls += 1

        payload: dict[str, Any] = {
            "model": self.config["model"],
            "messages": copy.deepcopy(messages),
            "temperature": self.config.get("temperature", 0.0),
            "max_tokens": self.config.get("max_tokens", 4096),
        }
        payload.update(copy.deepcopy(self.config.get("extra_body") or {}))
        if tools:
            payload["tools"] = copy.deepcopy(tools)
            payload.setdefault("tool_choice", "auto")
        if response_format is not None:
            payload["response_format"] = response_format
        payload.update({key: value for key, value in overrides.items() if value is not None})

        normalize_response_format(payload, self.config)
        base_url = str(self.config["base_url"]).rstrip("/")
        request = urllib.request.Request(
            base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._credential()}",
            },
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=self.config.get("timeout", 300)) as response:
                data = json.load(response)
            choice = data["choices"][0]
            usage = data.get("usage") or {}
            with self.lock:
                self.tokens += int(usage.get("total_tokens") or 0)
            if self.journal is not None:
                self.journal.add(
                    "model_call",
                    role=self.role,
                    stage=self.stage,
                    request=payload,
                    response=data,
                    elapsed=time.monotonic() - started,
                )
            if choice.get("finish_reason") == "length":
                # Qwen can keep emitting prose/code after a complete JSON object.
                # When a JSON response is requested and a valid object prefix is
                # present, keep that object and record the length as a warning
                # rather than discarding an otherwise usable planning result.
                content = (choice.get("message") or {}).get("content")
                salvaged = None
                if isinstance(content, str) and (response_format is not None or payload.get("response_format")):
                    text = content.lstrip()
                    try:
                        salvaged, _end = json.JSONDecoder().raw_decode(text)
                    except json.JSONDecodeError:
                        salvaged = None
                    if salvaged is None:
                        start = text.find("{")
                        if start >= 0:
                            try:
                                salvaged, _end = json.JSONDecoder().raw_decode(text[start:])
                            except json.JSONDecodeError:
                                salvaged = None
                if salvaged is not None:
                    if self.journal is not None:
                        self.journal.add(
                            "model_call_length_salvaged",
                            role=self.role,
                            stage=self.stage,
                            content_chars=len(content or ""),
                            usage=usage,
                        )
                    data["i3agent_salvaged_length"] = True
                    return data
                raise RuntimeError(f"{self.role}: model response truncated at token limit")
            return data
        except Exception as error:
            detail = ""
            if isinstance(error, urllib.error.HTTPError):
                try:
                    body = error.read().decode("utf-8", "replace")
                    detail = body[:1500]
                except Exception:
                    detail = ""
            if self.journal is not None:
                self.journal.add(
                    "model_error",
                    role=self.role,
                    stage=self.stage,
                    request=payload,
                    error=type(error).__name__,
                    failure_kind=failure_kind(detail or error),
                    detail=detail,
                    status=getattr(error, "code", None),
                    elapsed=time.monotonic() - started,
                )
            raise

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        data = self.request(messages, **kwargs)
        message = data["choices"][0].get("message") or {}
        return message.get("content") or ""

    def json(self, instruction: str, value: Any, *, schema: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        response_format = {"type": "json_object"}
        if schema is not None:
            response_format = {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}
        messages = [
            {
                "role": "system",
                "content": instruction
                + "\nReturn exactly one JSON object and nothing else.",
            },
            {"role": "user", "content": json.dumps(value, ensure_ascii=False, default=str)},
        ]
        try:
            text = self.chat(messages, response_format=response_format, **kwargs)
        except RuntimeError as error:
            if "truncated" not in str(error):
                raise
            # One strict retry: some Qwen samples emit prose before the JSON
            # object and hit the completion cap without a parseable prefix.
            # A truncated structured answer needs more room, never less, so
            # double the requested budget (bounded by the model profile).
            requested = kwargs.get("max_tokens")
            if requested is None:
                requested = self.config.get("max_tokens", 4096)
            retry_kwargs = {
                **kwargs,
                "temperature": 0.0,
                "max_tokens": min(max(2 * int(requested), 2048),
                                  max(int(requested), int(self.config.get("retry_max_tokens", 16384)))),
            }
            strict = copy.deepcopy(messages)
            if strict and strict[0].get("role") == "system":
                # Qwen's template rejects a second system message; merge the
                # strict instruction into the existing leading system turn.
                strict[0]["content"] = (
                    "Output exactly one JSON object now. No analysis, no markdown, no prose.\n"
                    + str(strict[0].get("content") or "")
                )
            else:
                strict = [
                    {
                        "role": "system",
                        "content": "Output exactly one JSON object now. No analysis, no markdown, no prose.",
                    },
                    *strict,
                ]
            text = self.chat(strict, response_format=response_format, **retry_kwargs)
            if self.journal is not None:
                self.journal.add("model_json_truncation_retry", role=self.role, stage=self.stage)
        try:
            return json.loads(text)
        except json.JSONDecodeError as error:
            raise ValueError(f"model did not return valid JSON: {error}: {text[:500]!r}") from error

    def save(self, path: str | Path) -> None:
        dump(path, {"role": self.role, "model": self.name, "calls": self.calls, "tokens": self.tokens})
