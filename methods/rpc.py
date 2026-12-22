"""Line-delimited JSON RPC between a benchmark worker and the controller.

The protocol is intentionally tiny and synchronous:

    Worker -> Controller:
        {"version": 1, "id": 1, "method": "act", "params": {...}}

    Controller -> Worker:
        {"version": 1, "id": 1, "result": {...}, "error": null}

Only public ``Observation`` / ``Action`` / checkpoint payloads cross this
boundary. Workers should reserve stdout for RPC and send native logs to
stderr or files.
"""

from __future__ import annotations

import json
import sys
import threading
import traceback
from pathlib import Path
from typing import Any, TextIO

from .base import Controller, ContractError

VERSION = 1


class RpcError(RuntimeError):
    pass


def encode(request_id: int, *, result: Any = None, error: str | None = None) -> str:
    return json.dumps(
        {"version": VERSION, "id": request_id, "result": result, "error": error},
        ensure_ascii=False,
        default=str,
    )


def decode(line: str, *, response: bool = False) -> dict[str, Any]:
    try:
        message = json.loads(line)
    except json.JSONDecodeError as error:
        raise RpcError(f"invalid JSONL RPC message: {error}") from error
    if not isinstance(message, dict):
        raise RpcError("RPC message must be an object")
    if message.get("version") != VERSION:
        raise RpcError(f"unsupported RPC version: {message.get('version')!r}")
    if not isinstance(message.get("id"), int):
        raise RpcError("RPC message requires an integer id")
    if not response and not isinstance(message.get("method"), str):
        raise RpcError("RPC message requires a method")
    return message


class RpcClient:
    """Worker side: write requests to stdout, read responses from stdin."""

    def __init__(self, reader: TextIO | None = None, writer: TextIO | None = None, timeout: float | None = None):
        self.reader = reader or sys.stdin
        self.writer = writer or sys.stdout
        self.timeout = timeout
        self._sequence = 0
        self._lock = threading.Lock()

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        with self._lock:
            self._sequence += 1
            request_id = self._sequence
        request = {
            "version": VERSION,
            "id": request_id,
            "method": method,
            "params": params or {},
        }
        self.writer.write(json.dumps(request, ensure_ascii=False, default=str) + "\n")
        self.writer.flush()
        line = self.reader.readline()
        if not line:
            raise RpcError("controller closed the RPC stream")
        response = decode(line, response=True)
        if response["id"] != request_id:
            raise RpcError(f"RPC id mismatch: expected {request_id}, got {response['id']}")
        if response.get("error"):
            raise RpcError(str(response["error"]))
        return response.get("result")

    # convenience wrappers used by adapters
    def configure(self, **changes: Any) -> Any:
        return self.call("configure", changes)

    def initialize(self, **params: Any) -> Any:
        return self.call("initialize", params)

    def act(self, observation: dict[str, Any]) -> Any:
        return self.call("act", {"observation": observation})

    def finish(self, **params: Any) -> Any:
        return self.call("finish", params)

    def checkpoint(self) -> Any:
        return self.call("checkpoint", {})

    def restore(self, snapshot: Any) -> Any:
        return self.call("restore", {"snapshot": snapshot})

    def discard(self) -> Any:
        return self.call("discard", {})

    def freeze(self) -> Any:
        return self.call("freeze", {})

    def rsi_summary(self, **params: Any) -> Any:
        return self.call("rsi_summary", params)


def dispatch(controller: Controller, message: dict[str, Any]) -> dict[str, Any]:
    """Dispatch one decoded request; used by the server and tests."""

    try:
        result = controller.rpc(message["method"], message.get("params") or {})
        return {"version": VERSION, "id": message["id"], "result": result, "error": None}
    except ContractError as error:
        return {"version": VERSION, "id": message["id"], "result": None, "error": f"contract: {error}"}
    except Exception as error:  # keep the worker alive; the case decides what to do
        if controller.journal is not None:
            controller.journal.add("rpc_error", method=message["method"], traceback=traceback.format_exc())
        return {
            "version": VERSION,
            "id": message["id"],
            "result": None,
            "error": f"{type(error).__name__}: {error}",
        }


def serve(controller: Controller, reader: TextIO | None = None, writer: TextIO | None = None) -> None:
    """Blocking controller-side server over a worker's stdout/stdin."""

    reader = reader or sys.stdin
    writer = writer or sys.stdout
    for line in reader:
        line = line.strip()
        if not line:
            continue
        message = decode(line)
        response = dispatch(controller, message)
        writer.write(json.dumps(response, ensure_ascii=False, default=str) + "\n")
        writer.flush()
        if message["method"] == "shutdown":
            break


def serve_in_thread(
    controller: Controller,
    reader: TextIO,
    writer: TextIO,
    *,
    name: str = "i3agent-rpc",
) -> threading.Thread:
    thread = threading.Thread(target=serve, args=(controller, reader, writer), name=name, daemon=True)
    thread.start()
    return thread


def write_jsonl(path: str | Path, rows: list[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def append_jsonl(path: str | Path, row: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
