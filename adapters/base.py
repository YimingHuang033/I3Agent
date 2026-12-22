"""Worker-side helpers shared by the four benchmark adapters.

Workers run inside each benchmark's own Python environment. They import this
module (via ``PYTHONPATH``) but never import controller-only methods.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from methods.rpc import RpcClient, append_jsonl

# Keep the real stdout for RPC before any native library can print to it.
RPC_STDOUT = sys.stdout
RPC_STDIN = sys.stdin


@dataclass
class WorkerConfig:
    benchmark: str
    method: str
    out_dir: Path
    native_root: Path
    user: str
    cases: list[str]
    settings: dict[str, Any] = field(default_factory=dict)
    seed: int = 42


def load_config(path: str | Path) -> WorkerConfig:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return WorkerConfig(
        benchmark=data["benchmark"],
        method=data["method"],
        out_dir=Path(data["out_dir"]),
        native_root=Path(data["native_root"]),
        user=data.get("user", ""),
        cases=list(data.get("cases") or []),
        settings=data.get("settings") or {},
        seed=int(data.get("seed", 42)),
    )


def rpc_client() -> RpcClient:
    """A client whose stdout is the original worker stdout.

    Call :func:`redirect_stdout` once at the start of a worker entrypoint.
    """

    return RpcClient(reader=RPC_STDIN, writer=RPC_STDOUT)


def redirect_stdout() -> None:
    """Send native logs to stderr; stdout is reserved for JSONL RPC."""

    sys.stdout = sys.stderr


class HistoryTracker:
    """Map native messages to stable public event IDs.

    ``append_messages`` accepts dicts with ``role`` and either ``content`` or
    ``tool_calls``. It returns all public events accumulated for the session.
    """

    def __init__(self):
        self.events: list[dict[str, Any]] = []
        self._seen: set[str] = set()

    def append(self, role: str, content: str, *, native_id: str | None = None, **extra: Any) -> str:
        if native_id and native_id in self._seen:
            return native_id
        event_id = native_id or f"e{len(self.events) + 1:04d}"
        self._seen.add(event_id)
        event: dict[str, Any] = {"id": event_id, "role": role, "content": content}
        event.update({key: value for key, value in extra.items() if value is not None})
        self.events.append(event)
        return event_id

    def append_messages(self, messages: Iterable[Any]) -> list[dict[str, Any]]:
        for index, message in enumerate(messages):
            if isinstance(message, dict):
                role = str(message.get("role") or "user")
                content = str(message.get("content") or "")
                tool_calls = message.get("tool_calls")
                native_id = str(message.get("id") or f"{role}-{index}")
                if role == "tool" and not content:
                    content = json.dumps(message, ensure_ascii=False)
                if tool_calls:
                    content = content or json.dumps(tool_calls, ensure_ascii=False)
                self.append(role, content, native_id=native_id)
            else:
                role = getattr(message, "role", "user")
                content = getattr(message, "content", None) or ""
                native_id = getattr(message, "id", None) or f"{role}-{index}"
                self.append(str(role), str(content), native_id=str(native_id))
        return self.events

    def reset(self) -> None:
        self.events = []
        self._seen = set()


def observation(
    *,
    tracker: HistoryTracker,
    native_ids: dict[str, str],
    context: dict[str, Any],
    tools: list[dict[str, Any]],
    capabilities: list[str],
    control: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "native_ids": native_ids,
        "context": context,
        "history": list(tracker.events),
        "tools": tools,
        "capabilities": capabilities,
    }
    if control:
        payload["control"] = control
    return payload


def write_json(path: str | Path, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    temp.replace(path)


def write_status(out_dir: Path, *, stage: str, status: str, detail: dict[str, Any] | None = None) -> None:
    path = out_dir / "status.json"
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data.setdefault("stages", {})[stage] = {
        "status": status,
        "detail": detail or {},
    }
    data["updated_at"] = __import__("datetime").datetime.now().isoformat()
    write_json(path, data)


def record_usage(
    out_dir: Path,
    *,
    role: str,
    stage: str,
    call_id: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    elapsed_sec: float = 0.0,
    retry: int = 0,
    error: str | None = None,
) -> None:
    append_jsonl(
        out_dir / "usage.jsonl",
        {
            "run_id": os.environ.get("I3AGENT_RUN_ID", ""),
            "attempt_id": os.environ.get("I3AGENT_ATTEMPT_ID", ""),
            "role": role,
            "stage": stage,
            "call_id": call_id,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "elapsed_sec": float(elapsed_sec),
            "retry": int(retry),
            "error": error,
        },
    )


def record_rsi_feedback(out_dir: Path, case_id: str, response: Any, *, extra: dict[str, Any] | None = None) -> None:
    """Persist the public theta/feedback result of one native case boundary."""
    if not isinstance(response, dict):
        return
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(case_id or "case"))[:120]
    payload = {
        "case_id": str(case_id or ""),
        "theta": response.get("theta"),
        "theta_hash": response.get("theta_hash"),
        "theta_updated": response.get("theta_updated"),
        "metadata": (response.get("metadata") if isinstance(response, dict) else None),
    }
    if extra:
        payload.update(extra)
    write_json(Path(out_dir) / "rsi" / f"{safe}.json", payload)


def record_rsi_summary(out_dir: Path, case_id: str, response: Any) -> None:
    if not isinstance(response, dict):
        return
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(case_id or "summary"))[:120]
    write_json(Path(out_dir) / "rsi" / f"summary_{safe}.json", {
        "case_id": str(case_id or ""),
        "summary": response.get("summary"),
        "token_count": response.get("token_count"),
        "rule_token_limit": response.get("rule_token_limit"),
        "theta_hash": response.get("theta_hash"),
    })


def write_trace(out_dir: Path, user: str, case: str, rows: Iterable[dict[str, Any]]) -> None:
    path = out_dir / "traces" / user / f"{case}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def blocked(out_dir: Path, *, reason: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    write_status(out_dir, stage="worker", status="blocked", detail={"reason": reason, **(detail or {})})
    return {"status": "blocked", "reason": reason}


def run_worker(
    benchmark: str,
    runner: Callable[[WorkerConfig, RpcClient], dict[str, Any]],
) -> int:
    """Common worker entrypoint.

    Usage from an adapter module::

        if __name__ == "__main__":
            raise SystemExit(run_worker("pi", run))
    """

    parser = argparse.ArgumentParser(description=f"I3Agent {benchmark} worker")
    parser.add_argument("--config", required=True, help="JSON worker config path")
    args = parser.parse_args()
    config = load_config(args.config)
    redirect_stdout()
    client = rpc_client()
    try:
        result = runner(config, client)
        write_json(config.out_dir / "worker_result.json", result)
        return 0 if result.get("status") not in {"failed", "blocked"} else 2
    except Exception as error:  # keep the full traceback in worker stderr/log
        write_status(
            config.out_dir,
            stage="worker",
            status="failed",
            detail={"error": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()},
        )
        traceback.print_exc()
        return 1
