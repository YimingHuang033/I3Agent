from __future__ import annotations

import io
import json

from methods.base import Controller, Method
from methods.rpc import RpcClient, dispatch, encode, decode, serve


class EchoMethod(Method):
    method_id = "echo"

    def act(self, observation, repair=None):
        return {"type": "respond", "text": observation["history"][-1]["content"]}


def test_encode_decode_roundtrip():
    request = json.dumps({"version": 1, "id": 7, "method": "act", "params": {}})
    message = decode(request)
    assert message["id"] == 7
    assert message["method"] == "act"
    response = json.loads(encode(7, result={"ok": True}))
    assert response["result"]["ok"] is True


def test_dispatch_act():
    controller = Controller(EchoMethod(None))
    controller.initialize(
        {
            "session_id": "s1",
            "context": {},
            "capabilities": ["respond"],
            "tools": [],
        }
    )
    response = dispatch(
        controller,
        {
            "version": 1,
            "id": 1,
            "method": "act",
            "params": {
                "observation": {
                    "native_ids": {},
                    "context": {},
                    "history": [{"id": "e1", "role": "user", "content": "hi"}],
                    "tools": [],
                    "capabilities": ["respond"],
                }
            },
        },
    )
    assert response["error"] is None
    assert response["result"]["action"]["text"] == "hi"


def test_stdio_server():
    controller = Controller(EchoMethod(None))
    requests = io.StringIO(
        json.dumps(
            {
                "version": 1,
                "id": 1,
                "method": "initialize",
                "params": {"session_id": "s", "context": {}, "capabilities": ["respond"], "tools": []},
            }
        )
        + "\n"
        + json.dumps(
            {
                "version": 1,
                "id": 2,
                "method": "act",
                "params": {
                    "observation": {
                        "native_ids": {},
                        "context": {},
                        "history": [{"id": "e1", "role": "user", "content": "hello"}],
                        "tools": [],
                        "capabilities": ["respond"],
                    }
                },
            }
        )
        + "\n"
    )
    out = io.StringIO()
    serve(controller, reader=requests, writer=out)
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines[0]["result"]["session_id"] == "s"
    assert lines[1]["result"]["action"]["text"] == "hello"


def test_client_reads_response_without_request_method():
    client = RpcClient(reader=io.StringIO(encode(1, result={"ok": True}) + "\n"), writer=io.StringIO())
    assert client.call("initialize") == {"ok": True}
