"""JSONL RPC protocol separating Controller (methods/RSI) from Benchmark Workers."""
from __future__ import annotations

import json
import selectors
import subprocess
import sys
from typing import Any, TextIO

from .base import Method, Observation


def handle_rpc_request(method_impl: Method, req: dict[str, Any]) -> dict[str, Any]:
    """Dispatch a single JSONL RPC request dict to a Method instance."""
    req_id = req.get("id")
    rpc_method = req.get("method")
    params = req.get("params") or {}
    try:
        if rpc_method == "initialize":
            method_impl.begin(
                session_id=params["session_id"],
                context=params.get("context", {}),
                capabilities=params.get("capabilities", ["ask", "respond"]),
                tools=params.get("tools"),
                theta_hash=params.get("theta_hash"),
            )
            result: Any = {"ok": True}
        elif rpc_method == "act":
            obs: Observation = params  # type: ignore[assignment]
            result = method_impl.act(obs)
        elif rpc_method == "finish":
            result = method_impl.end()
        elif rpc_method == "checkpoint":
            result = method_impl.checkpoint()
        elif rpc_method == "restore":
            method_impl.restore(params["checkpoint"])
            result = {"ok": True}
        elif rpc_method == "discard":
            method_impl.discard()
            result = {"ok": True}
        else:
            raise ValueError(f"unknown RPC method: {rpc_method!r}")
        return {"version": 1, "id": req_id, "result": result, "error": None}
    except Exception as exc:
        return {"version": 1, "id": req_id, "result": None, "error": f"{type(exc).__name__}: {exc}"}


def serve_stdio(method_impl: Method, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    """Run synchronous JSONL RPC loop over stdin/stdout."""
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        resp = handle_rpc_request(method_impl, req)
        stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        stdout.flush()


class RemoteControllerClient:
    """Worker-side client invoking the Controller over stdin/stdout JSONL RPC."""

    def __init__(self, command: list[str], timeout: float = 180.0) -> None:
        self.command = command
        self.timeout = timeout
        self.proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._seq = 0

    def call(self, rpc_method: str, params: dict[str, Any]) -> Any:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self._seq += 1
        req = {"version": 1, "id": self._seq, "method": rpc_method, "params": params}
        self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

        with selectors.DefaultSelector() as sel:
            sel.register(self.proc.stdout, selectors.EVENT_READ)
            if not sel.select(self.timeout):
                raise TimeoutError(f"RPC timeout waiting for {rpc_method}")
        raw = self.proc.stdout.readline()
        if not raw:
            raise RuntimeError("RPC peer closed stream unexpectedly")
        resp = json.loads(raw)
        if resp.get("id") != req["id"]:
            raise RuntimeError("RPC response ID mismatch")
        if resp.get("error"):
            raise RuntimeError(f"RPC error: {resp['error']}")
        return resp["result"]

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.proc.stdin:
            self.proc.stdin.close()
        if self.proc.stdout:
            self.proc.stdout.close()
