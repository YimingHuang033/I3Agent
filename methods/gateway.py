"""Audited OpenAI-compatible model gateway.

Workers and the controller can point at one local URL. The gateway routes by
model name, forwards to the configured upstream, and records usage. It never
stores plaintext credentials and never reads benchmark-private state.

Streaming and non-streaming requests share the same credential policy.
"""

from __future__ import annotations

import json
import http.client
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from .core import Journal, failure_kind, normalize_messages, normalize_response_format, normalize_tool_choice


class Gateway:
    def __init__(
        self,
        routes: dict[str, tuple[dict[str, Any], str]],
        journal: Journal | None = None,
        *,
        embed: Callable[[list[str]], list[list[float]]] | None = None,
        transcripts: Journal | None = None,
        case_budget: tuple[Path, int] | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
    ):
        self.last_success = time.monotonic()
        self.transcripts = transcripts
        self.case_budget = case_budget
        self.case_calls: dict[str, int] = {}
        self.case_lock = threading.Lock()
        self.routes = dict(routes)
        self._go_session = uuid.uuid4().hex
        for config, role in self.routes.values():
            if config.get("key_env") == "OPENCODE_GO_API_KEY":
                if (config.get("base_url") != "https://opencode.ai/zen/go/v1"
                        or role not in {"user", "judge", "live_judge"}):
                    raise ValueError("invalid OpenCode Go route")
        self.journal = journal
        self.embed = embed
        self._server = ThreadingHTTPServer((host, port), self._handler_class())
        self._server.daemon_threads = True
        self.host = host
        self.port = self._server.server_address[1]
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/v1"

    def start(self) -> "Gateway":
        self._thread = threading.Thread(target=self._server.serve_forever, name="i3agent-gateway", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def __enter__(self) -> "Gateway":
        return self.start()

    def __exit__(self, *_exc: Any) -> None:
        self.stop()

    def route(self, model: str) -> tuple[dict[str, Any], str]:
        if model in self.routes:
            return self.routes[model]
        # Native configs sometimes prefix provider names (e.g. "openai/...").
        candidates = [key for key in self.routes if model.endswith(key) or key.endswith(model)]
        if len(candidates) == 1:
            return self.routes[candidates[0]]
        raise KeyError(f"no gateway route for model {model!r}")

    def reserve_case_call(self, model: str) -> bool:
        if self.case_budget is None or self.route(model)[1] != "actor":
            return True
        marker, limit = self.case_budget
        case = marker.read_text(encoding="utf-8") if marker.exists() else "setup"
        with self.case_lock:
            used = self.case_calls.get(case, 0)
            if used >= limit:
                if self.journal:
                    self.journal.add("case_budget_exhausted", case=case, calls=used, limit=limit)
                return False
            self.case_calls[case] = used + 1
            if self.journal:
                self.journal.add("case_call_reserved", case=case, ordinal=used + 1, limit=limit)
            return True

    def _credential(self, config: dict[str, Any]) -> str:
        key_env = config.get("key_env")
        api_key = config.get("api_key") or ("EMPTY" if not key_env else None)
        if key_env:
            import os

            api_key = os.environ.get(str(key_env))
            if not api_key:
                raise RuntimeError(f"missing credential environment variable {key_env}")
        return str(api_key)

    def _open(self, request, config, *, timeout=None):
        if config.get("key_env") == "OPENCODE_GO_API_KEY":
            if request.full_url != "https://opencode.ai/zen/go/v1/chat/completions":
                raise ValueError("unexpected OpenCode Go endpoint")
            role = next(name for route, name in self.routes.values() if route is config)
            request.add_header("x-opencode-session", f"i3agent-{self._go_session}-{role}")
            request.add_header("User-Agent", "I3Agent/1.0")
            request.add_unredirected_header("Authorization", request.headers.pop("Authorization"))
        seconds = timeout or config.get("timeout", 300)
        if config.get("upstream_timeout"):
            seconds = min(seconds, config["upstream_timeout"])
        return urllib.request.urlopen(request, timeout=seconds)

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, _format: str, *_args: Any) -> None:  # noqa: A003
                return

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                path = self.path.rstrip("/")
                if path in {"/health", "/v1/health"}:
                    self._send(200, {"status": "ok", "routes": sorted(gateway.routes)})
                elif path in {"/models", "/v1/models"}:
                    # Native harnesses (e.g. MemPABench preflight) verify that
                    # the named model is served before any scored call.
                    self._send(
                        200,
                        {
                            "object": "list",
                            "data": [
                                {"id": model, "object": "model", "owned_by": "i3agent"}
                                for model in sorted(gateway.routes)
                            ],
                        },
                    )
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send(400, {"error": "invalid JSON body"})
                    return
                if self.path.rstrip("/").endswith("/chat/completions"):
                    self._chat(payload)
                elif self.path.rstrip("/").endswith("/embeddings"):
                    self._embeddings(payload)
                else:
                    self._send(404, {"error": "not found"})

            def _chat(self, payload: dict[str, Any]) -> None:
                if gateway.case_budget is not None:
                    try:
                        allowed = gateway.reserve_case_call(str(payload.get("model") or ""))
                    except KeyError as error:
                        self._send(404, {"error": str(error)})
                        return
                    if not allowed:
                        self._send(403, {"error": "this case exhausted its actor call budget"})
                        return
                if payload.get("stream"):
                    self._chat_stream(payload)
                    return
                model = str(payload.get("model") or "")
                try:
                    config, role = gateway.route(model)
                except KeyError as error:
                    self._send(404, {"error": str(error)})
                    return
                upstream_payload = self._prepare_chat(payload, config, role)
                if upstream_payload is None:
                    return
                started = time.monotonic()
                call_id = uuid.uuid4().hex
                status, data = gateway._forward(config, "/chat/completions", upstream_payload)
                if status == 200:
                    gateway.last_success = time.monotonic()
                if gateway.transcripts is not None:
                    gateway.transcripts.add(
                        "transport_call", call_id=call_id, role=role,
                        request=upstream_payload, response=data, status=status,
                        elapsed=time.monotonic() - started,
                    )
                if gateway.journal is not None:
                    gateway.journal.add(
                        "gateway_call",
                        call_id=call_id,
                        role=role,
                        model=model,
                        upstream_model=config["model"],
                        status=status,
                        elapsed=time.monotonic() - started,
                        finish_reasons=[choice.get("finish_reason") for choice in (data or {}).get("choices", [])],
                        usage=(data or {}).get("usage") if isinstance(data, dict) else None,
                        error=None if status < 400 else (data or {}).get("error"),
                        failure_kind=failure_kind(data) if status >= 400 else None,
                    )
                self._send(status, data if isinstance(data, dict) else {"error": "invalid upstream response"})

            def _prepare_chat(self, payload, config, role):
                upstream = dict(payload, model=config["model"])
                upstream.update(config.get("extra_body") or {})
                normalize_response_format(upstream, config)
                try:
                    normalize_tool_choice(upstream, config)
                except ValueError as exc:
                    if gateway.journal is not None:
                        gateway.journal.add("gateway_call", role=role, status=400, error=str(exc),
                                            failure_kind="tool_choice", rejected_locally=True)
                    self._send(400, {"error": str(exc)})
                    return None
                normalize_messages(upstream, config)
                return upstream

            def _chat_stream(self, payload: dict[str, Any]) -> None:
                """Relay SSE frames unchanged; MemPABench's judge only streams."""
                model = str(payload.get("model") or "")
                try:
                    config, role = gateway.route(model)
                except KeyError as error:
                    self._send(404, {"error": str(error)})
                    return
                upstream_payload = self._prepare_chat(payload, config, role)
                if upstream_payload is None:
                    return
                started = time.monotonic()
                call_id = uuid.uuid4().hex
                usage = None
                finish_reasons: list[Any] = []
                status = 200
                error: Any = None
                try:
                    request = urllib.request.Request(
                        str(config.get("base_url") or "").rstrip("/") + "/chat/completions",
                        data=json.dumps(upstream_payload, ensure_ascii=False).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {gateway._credential(config)}",
                        },
                    )
                    with gateway._open(request, config) as response:
                        status = response.status
                        self.send_response(status)
                        self.send_header("Content-Type", "text/event-stream")
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        self.close_connection = True
                        for raw in response:
                            self.wfile.write(raw)
                            self.wfile.flush()
                            line = raw.decode("utf-8", "replace").strip()
                            if not line.startswith("data:"):
                                continue
                            data_line = line[5:].strip()
                            if not data_line or data_line == "[DONE]":
                                continue
                            try:
                                frame = json.loads(data_line)
                            except json.JSONDecodeError:
                                continue
                            if isinstance(frame, dict) and frame.get("usage"):
                                usage = frame["usage"]
                            for choice in (frame.get("choices") or []) if isinstance(frame, dict) else []:
                                if choice.get("finish_reason"):
                                    finish_reasons.append(choice["finish_reason"])
                except urllib.error.HTTPError as http_error:
                    status = http_error.code
                    try:
                        error = json.loads(http_error.read().decode("utf-8", "replace"))
                    except Exception:
                        error = f"upstream HTTP {status}"
                    self._send(status, {"error": error})
                except Exception as exception:  # noqa: BLE001
                    status = 500
                    error = f"{type(exception).__name__}: {exception}"
                    try:
                        self._send(500, {"error": error})
                    except Exception:
                        pass
                finally:
                    if status == 200 and error is None:
                        gateway.last_success = time.monotonic()
                    if gateway.journal is not None:
                        gateway.journal.add(
                            "gateway_call",
                            call_id=call_id,
                            role=role,
                            model=model,
                            upstream_model=config["model"],
                            status=status,
                            elapsed=time.monotonic() - started,
                            finish_reasons=finish_reasons,
                            usage=usage,
                            error=error,
                            failure_kind=failure_kind(error) if error else None,
                            streamed=True,
                        )

            def _embeddings(self, payload: dict[str, Any]) -> None:
                model = str(payload.get("model") or "")
                inputs = payload.get("input")
                if isinstance(inputs, str):
                    inputs = [inputs]
                if not isinstance(inputs, list) or not all(isinstance(x, str) for x in inputs):
                    self._send(400, {"error": "embedding input must be a string or list of strings"})
                    return
                try:
                    config, role = gateway.route(model)
                except KeyError:
                    config, role = ({}, "retrieval")
                started = time.monotonic()
                if gateway.embed is not None:
                    try:
                        vectors = gateway.embed(inputs)
                    except Exception as exc:
                        if gateway.journal:
                            gateway.journal.add("gateway_embedding", role=role, model=model, status=422,
                                                count=len(inputs), elapsed=time.monotonic()-started,
                                                error=type(exc).__name__)
                        self._send(422, {"error": "embedding unavailable: " + type(exc).__name__})
                        return
                    status = 200
                    gateway.last_success = time.monotonic()
                    data = {
                        "object": "list",
                        "model": model,
                        "data": [
                            {"object": "embedding", "index": index, "embedding": vector}
                            for index, vector in enumerate(vectors)
                        ],
                        "usage": {"prompt_tokens": sum(len(x) for x in inputs), "total_tokens": 0},
                    }
                else:
                    upstream_payload = dict(payload)
                    upstream_payload["model"] = config.get("model", model)
                    status, data = gateway._forward(config, "/embeddings", upstream_payload)
                if gateway.journal is not None:
                    gateway.journal.add(
                        "gateway_embedding",
                        role=role,
                        model=model,
                        status=status,
                        elapsed=time.monotonic() - started,
                        count=len(inputs),
                    )
                self._send(status, data if isinstance(data, dict) else {"error": "invalid upstream response"})

        return Handler

    def _forward(
        self,
        config: dict[str, Any],
        path: str,
        payload: dict[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        base_url = str(config.get("base_url") or "").rstrip("/")
        if not base_url:
            return 500, {"error": "gateway route has no base_url"}
        key_env = config.get("key_env")
        api_key = config.get("api_key") or ("EMPTY" if not key_env else None)
        if key_env:
            import os

            api_key = os.environ.get(str(key_env))
            if not api_key:
                return 500, {"error": f"missing credential environment variable {key_env}"}
        go = key_env == "OPENCODE_GO_API_KEY"
        timeout = config.get("timeout", 300)
        per_try = min(90, config.get("attempt_timeout", 90))
        attempts = 2 if go and timeout >= 2 * per_try + 15 else 1
        for index in range(attempts):
            request = urllib.request.Request(
                base_url + path,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            )
            started = time.monotonic()
            delay = 2
            try:
                with self._open(request, config, timeout=per_try if attempts == 2 else timeout) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                retry_after = (error.headers or {}).get("Retry-After")
                if retry_after:
                    delay = int(retry_after) if retry_after.isdigit() else 31
                if (index+1 >= attempts or error.code not in (429, 502, 503, 504)
                        or delay > 30 or timeout < delay + 2*per_try):
                    try:
                        return error.code, json.loads(error.read().decode("utf-8", "replace"))
                    except Exception:
                        return error.code, {"error": f"upstream HTTP {error.code}"}
                    finally:
                        error.close()
                reason = f"http_{error.code}"
                error.close()
            except Exception as error:
                transient = isinstance(getattr(error, "reason", error),
                                       (TimeoutError, ConnectionError, http.client.IncompleteRead))
                if not transient or index+1 >= attempts:
                    return 500, {"error": f"{type(error).__name__}: {error}"}
                reason = type(error).__name__
            if self.journal:
                role = next(name for route, name in self.routes.values() if route is config)
                self.journal.add("gateway_retry", role=role, reason=reason, usage=None,
                                 delay=delay, elapsed=time.monotonic()-started)
            time.sleep(delay)
        raise AssertionError("request attempts exhausted")
