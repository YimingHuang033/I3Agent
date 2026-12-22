"""One CPU encoder per allocation. Loopback-only, bounded batches, no persistent text."""
from __future__ import annotations

import atexit
from collections import OrderedDict
from concurrent.futures import Future
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
import time


class BatchEncoder:
    def __init__(self, encode, capacity=2048, batch=16, delay=.012):
        self.encode, self.capacity, self.batch, self.delay = encode, capacity, batch, delay
        self.cache = OrderedDict()
        self.jobs = queue.Queue(maxsize=256)
        self.thread = threading.Thread(target=self._consume, daemon=True)
        self.thread.start()

    def submit(self, texts):
        result = Future()
        self.jobs.put_nowait((texts, result))
        return result

    def _consume(self):
        while True:
            group = [self.jobs.get()]
            deadline = time.monotonic() + self.delay
            while sum(len(t) for t, _ in group) < self.batch and len(group) < self.batch:
                try:
                    group.append(self.jobs.get(timeout=max(0, deadline-time.monotonic())))
                except queue.Empty:
                    break
            try:
                texts = [t for ts, _ in group for t in ts]
                keys = [hashlib.sha256(t.encode()).digest() for t in texts]
                values, needed = {}, {}
                for key, text in zip(keys, texts):
                    if key in self.cache:
                        self.cache.move_to_end(key)
                        values[key] = self.cache[key]
                    else:
                        needed[key] = text
                missing = list(needed)
                for i in range(0, len(missing), self.batch):
                    part = missing[i:i+self.batch]
                    vectors = self.encode([needed[k] for k in part])
                    if len(part) != len(vectors):
                        raise ValueError("encoder returned wrong vector count")
                    for key, vector in zip(part, vectors):
                        values[key] = self.cache[key] = vector
                        if len(self.cache) > self.capacity:
                            self.cache.popitem(last=False)
                start = 0
                for ts, result in group:
                    result.set_result([values[k] for k in keys[start:start+len(ts)]])
                    start += len(ts)
                print(json.dumps(dict(time=time.time(),requests=len(group),texts=len(keys),
                                      encoded=len(missing),cached_or_merged=len(keys)-len(missing))),flush=True)
            except Exception as exc:
                for _, result in group:
                    if not result.done():
                        result.set_exception(exc)


def serve(model_path, ready):
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(model_path, device="cpu")
    def encode(texts):
        return model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()
    encode(["warmup"])
    batcher = BatchEncoder(encode)
    token = secrets.token_hex(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/encode" or not secrets.compare_digest(self.headers.get("Authorization", ""),token):
                return self.send_error(403)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8*1024*1024:
                return self.send_error(413)
            try:
                texts = json.loads(self.rfile.read(size))
                if not isinstance(texts,list) or not all(isinstance(x,str) for x in texts):
                    return self.send_error(400)
                body = json.dumps(batcher.submit(texts).result(timeout=45)).encode()
            except Exception as exc:
                print("encode_error", type(exc).__name__, flush=True)
                return self.send_error(503)
            self.send_response(200)
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    temp = ready.with_suffix(".tmp")
    temp.write_text(json.dumps([server.server_port, token, str(Path(model_path).resolve())]))
    temp.replace(ready)
    server.serve_forever()


def request(endpoint, model, texts):
    port, token, expected = json.loads(Path(endpoint).read_text())
    if str(Path(model).resolve()) != expected:
        raise ValueError("embedding weights differ from allocation")
    conn = http.client.HTTPConnection("127.0.0.1",port,timeout=50)
    try:
        conn.request("POST","/encode",json.dumps(texts).encode(),{"Authorization":token})
        resp = conn.getresponse()
        if resp.status != 200:
            raise RuntimeError(f"encoder HTTP {resp.status}")
        vectors = json.load(resp)
        if len(vectors) != len(texts):
            raise RuntimeError("embedding length mismatch")
        return vectors
    finally:
        conn.close()


class EncoderProcess:
    def __init__(self, python, model, log):
        self.directory = tempfile.TemporaryDirectory(prefix="i3-encoder-")
        self.endpoint = Path(self.directory.name)/"ready.json"
        self.model = Path(model).resolve()
        self.lock = threading.Lock()
        self.proc = None
        self.python = Path(python).absolute()
        self.log = Path(log)
        atexit.register(self.close)

    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None and self.endpoint.exists():
                return self.endpoint
            if not self.endpoint.parent.is_dir():
                self.directory = tempfile.TemporaryDirectory(prefix="i3-encoder-")
                self.endpoint = Path(self.directory.name)/"ready.json"
            self.endpoint.unlink(missing_ok=True)
            env = {k:v for k,v in os.environ.items() if not k.endswith(("_KEY","_TOKEN","_SECRET"))}
            if env.get("I3_Q4_WORKERS"):
                extra = Path(env["I3_Q4_WORKERS"])/"q4life"
                if extra.is_dir():
                    env["PYTHONPATH"] = str(extra)+os.pathsep+env.get("PYTHONPATH","")
            env.update(OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",
                       RAYON_NUM_THREADS="1",TOKENIZERS_PARALLELISM="false",
                       HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",PYTHONUNBUFFERED="1")
            self.log.parent.mkdir(exist_ok=True, parents=True)
            with self.log.open("ab") as f:
                self.proc = subprocess.Popen([str(self.python),str(Path(__file__).resolve()),
                    str(self.model),str(self.endpoint)], env=env, stdout=f, stderr=f,
                    stdin=subprocess.DEVNULL)
            deadline = time.monotonic()+180
            while self.proc.poll() is None and time.monotonic()<deadline:
                if self.endpoint.exists():
                    return self.endpoint
                time.sleep(.25)
            self.close()
            raise RuntimeError(f"STITCH encoder startup failed; inspect {self.log}")

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.directory.cleanup()


if __name__ == "__main__":
    serve(sys.argv[1],Path(sys.argv[2]))
