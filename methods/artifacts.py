"""Separate operational logs from result artifacts; read legacy attempts intact."""
from __future__ import annotations

from pathlib import Path


def attempt_logs(attempt: Path) -> Path:
    attempt = Path(attempt).resolve()
    # Historical runs remain immutable and readable at their original locations.
    legacy = attempt / "logs"
    if legacy.exists():
        return legacy
    for parent in attempt.parents:
        if parent.name == "results":
            return parent.parent / "logs" / attempt.relative_to(parent)
    return legacy


def gateway_log(attempt: Path) -> Path:
    legacy = Path(attempt) / "gateway.jsonl"
    return legacy if legacy.exists() else attempt_logs(attempt) / "gateway.jsonl"


def lifesim_native_logs(attempt: Path) -> Path:
    native = Path(attempt) / "native" / "lifesim"
    return native if native.exists() else Path(attempt) / "logs"
