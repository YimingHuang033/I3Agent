"""Abstract BenchmarkAdapter and public-observation sanitization helpers."""
from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

FORBIDDEN_HIDDEN_KEYS: frozenset[str] = frozenset(
    {
        "hidden_intent",
        "hidden_intents",
        "intent",
        "sub_intents",
        "gold_profile",
        "gold_preferences",
        "rubric",
        "rubrics",
        "resolved_gt",
        "simulator_prompt",
        "emotion",
        "memory_similarity",
        "eval_result",
    }
)


def strip_hidden_fields(payload: Any) -> Any:
    """Recursively remove forbidden simulator/evaluator hidden fields before exposing to Controller."""
    if isinstance(payload, dict):
        return {
            k: strip_hidden_fields(v)
            for k, v in payload.items()
            if k not in FORBIDDEN_HIDDEN_KEYS
        }
    if isinstance(payload, list):
        return [strip_hidden_fields(item) for item in payload]
    return copy.deepcopy(payload)


class BenchmarkAdapter(ABC):
    """Base contract for wrapping one native benchmark worker."""

    benchmark_id: str = "base"
    decision_boundary: str = ""
    frozen_memory_config: dict[str, Any] = {}
    capabilities: list[str] = ["ask", "respond"]

    def __init__(self, repo_root: str | Path) -> None:
        self.repo_root = Path(repo_root)

    @abstractmethod
    def build_native_command(self, run_spec: dict[str, Any], out_dir: Path) -> list[str]:
        """Build the exact native CLI argv for this run_spec."""

    def sanitize_context(self, raw_context: dict[str, Any]) -> dict[str, Any]:
        return strip_hidden_fields(raw_context)
