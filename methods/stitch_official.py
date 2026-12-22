"""Official STITCH pipeline adapter.

The upstream code is pinned under ``vendor/stitch`` (commit ``11151295...``) and
runs in its own venv. If either is absent, the cell is ``blocked``. This module
is intentionally a thin driver: the official CLI modules do the retrieval work.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import threading
import signal
import time

from .stitch_encoder import EncoderProcess, request
from pathlib import Path
from typing import Any

from .core import digest, dump
from .base import Action, BlockedError, Method, Observation, public_view
from .policy import ACTION_SCHEMA, action_schema, stop_hint, tool_requirements


class StitchOfficialMethod(Method):
    method_id = "stitch_official"

    def __init__(self, model: Any, config: dict[str, Any] | None = None, journal: Any = None):
        super().__init__(model, config, journal)
        self.root = Path(__file__).resolve().parents[1]
        self.upstream = Path(self.config.get("upstream_path") or self.root / "vendor/stitch")
        self.python = Path(self.config.get("python_path") or self.root / "vendor/stitch-venv/bin/python")
        self.upstream = self.upstream.resolve()
        if os.name == "nt" and self.python.parts[-2:] == ("bin", "python"):
            self.python = self.python.parent.parent / "Scripts" / "python.exe"
        # Keep the venv entry point even when bin/python is a symlink.
        self.python = self.python.absolute()
        self._encoder = None
        self._encoder_lock = threading.Lock()
        self._stage = None
        self.failed = threading.Event()

    def _require(self) -> None:
        if not self.upstream.exists():
            raise BlockedError(
                f"official STITCH upstream not found at {self.upstream}; "
                "install the pinned commit under vendor/stitch"
            )
        if not self.python.exists():
            raise BlockedError(
                f"official STITCH venv python not found at {self.python}; "
                "create vendor/stitch-venv from vendor/stitch requirements"
            )

    def _encode(self, texts: list[str]) -> list[list[float]]:
        self._require()
        model_path = Path(self.config.get("embedding_path") or self.root / "vendor/models/Qwen3-Embedding-0.6B")
        if not model_path.exists():
            raise BlockedError(f"STITCH embedding model not found at {model_path}")
        endpoint = os.getenv("I3_STITCH_ENDPOINT")
        if not endpoint:
            with self._encoder_lock:
                if self._encoder is None:
                    interpreter = self.root / ".venvs/lifesim/bin/python"
                    log = self.journal.path.parent if self.journal else self.root / "logs"
                    self._encoder = EncoderProcess(interpreter if interpreter.exists() else self.python,
                                                   model_path, log/"encoder.log")
                endpoint = self._encoder.start()
        return request(endpoint, model_path, texts)

    def cancel_stage(self):
        proc = self._stage
        if proc is None or proc.poll() is not None:
            return
        try:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait(timeout=5)
        except ProcessLookupError:
            pass

    def _run_stage(self, stage, command, env, log, deadline):
        started = last = time.monotonic()
        journal = self.journal
        files = [Path(log.name)]
        if journal:
            files.append(journal.path.parent / "gateway.jsonl")
        def progress():
            return tuple(f.stat().st_size if f.is_file() else 0 for f in files)
        previous = progress()
        outcome = "failed"
        try:
            if self.failed.is_set() or started >= deadline:
                raise TimeoutError("STITCH pipeline deadline reached")
            if journal:
                journal.add("stitch_stage_start", stage=stage)
            proc = self._stage = subprocess.Popen(
                [str(self.python), *command], cwd=self.upstream, env=env, stdout=log,
                stderr=subprocess.STDOUT, start_new_session=os.name=="posix",
                stdin=subprocess.DEVNULL)
            idle = float(self.config.get("stage_idle_seconds", 240))
            limit = min(started + float(self.config.get("stage_timeout", 600)), deadline)
            while True:
                now = time.monotonic()
                if now >= limit or now-last >= idle:
                    outcome = "deadline" if now >= limit else "no_progress"
                    raise TimeoutError(f"STITCH {stage}: {outcome} after {now-started:.1f}s")
                try:
                    rc = proc.wait(timeout=min(3, limit-now, idle-(now-last)))
                except subprocess.TimeoutExpired:
                    current = progress()
                    if current != previous:
                        previous, last = current, time.monotonic()
                    continue
                if rc:
                    raise RuntimeError(f"STITCH {stage} exited {rc}; see pipeline.log")
                outcome = "ok"
                return
        finally:
            if outcome != "ok":
                self.failed.set()
                self.cancel_stage()
            self._stage = None
            if journal:
                journal.add("stitch_stage_end", stage=stage, outcome=outcome,
                            elapsed=time.monotonic()-started)

    def retrieve(self, public: dict[str, Any], state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        self._require()
        # Simultaneous attempts can have identical histories but distinct gateway URLs.
        parent = self.journal.path.parent if self.journal is not None else self.root / "results"
        out = parent / "stitch" / digest(public.get("history", []))[:16]
        out.mkdir(parents=True, exist_ok=True)
        (out / "notes").mkdir(exist_ok=True)
        turns = [
            {
                "id": f"conv-1_turn_{index + 1}",
                "role": "agent" if event.get("role") == "assistant" else event.get("role", "user"),
                "content": str(event.get("content") or ""),
                "partition": ["conv-1"],
            }
            for index, event in enumerate(public.get("history", []))
            if event.get("role") != "system"
        ]
        (out / "turns.jsonl").write_text(
            "\n".join(json.dumps(turn, ensure_ascii=False) for turn in turns) + "\n",
            encoding="utf-8",
        )
        if turns:
            (out / "questions.jsonl").write_text(
                json.dumps(
                    {
                        "id": "conv-1_question_1",
                        "content": turns[-1]["content"],
                        "type": "FREE_FORM",
                        "answer_type": "ANSWER_TYPE_FREEFORM",
                        "question_turn_ids": [turn["id"] for turn in turns],
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )

        # The upstream configs are JSON. The old pilot rewrote them to point at
        # the local gateway / file-backed notes. Keep that shape here.
        actor = self.model.config
        base_url = str(actor.get("base_url") or "").rstrip("/")
        api_key = os.environ.get(str(actor.get("key_env") or ""), "EMPTY")
        lm = {
            "provider": "LANGUAGE_MODEL_PROVIDER_OPENAI",
            "model_name": "openai/" + str(actor.get("model")),
            "temperature": 0,
            "max_tokens": actor.get("max_tokens", 4096),
            "openai_config": {"api_key": api_key, "api_base": base_url},
        }
        emb = {
            "provider": "EMBEDDING_MODEL_PROVIDER_OPENAI",
            "model_name": "openai/text-embedding-3-small",
            "max_concurrent": 1,
            "openai_config": {"api_key": "LOCAL", "api_base": base_url},
        }

        def transform(value: Any) -> Any:
            if isinstance(value, dict):
                return {
                    key: copy.deepcopy(lm)
                    if "language_model_provider_config" in key
                    else copy.deepcopy(emb)
                    if key in {"encoder_config", "query_embedding_model_provider_config"}
                    else transform(item)
                    for key, item in value.items()
                    if key != "qdrant_config_turn_collection"
                }
            if isinstance(value, list):
                return [transform(item) for item in value]
            if isinstance(value, str) and value.startswith("path/to/"):
                target = "notes" if "structured_turn_notes.jsonl" in value else ""
                return str(out / target / Path(value).name)
            return value

        names = [
            "dataset_description",
            "segment_level_note_maintainer",
            "event_type_labeler",
            "turn_level_note_generator",
            "label_based_context_retrieval",
        ]
        for name in names:
            source = self.upstream / "sample_config_files" / f"{name}_config.json"
            if not source.exists():
                raise BlockedError(f"official STITCH config missing: {source}")
            data = transform(json.loads(source.read_text(encoding="utf-8")))
            if name == "dataset_description":
                data["dataset_description_config"].update(
                    dataset_type="observed personal assistant conversation", sample_rate=1.0
                )
            if name == "event_type_labeler":
                data["event_type_labeler_config"]["max_workers"] = 1
            dump(out / f"{name}.json", data)

        commands = [
            ["-c", "from came_bench.proto import LanguageModelProviderConfig"],
            ["-m", "method_stitch.dataset_description", "-c", str(out / "dataset_description.json")],
            ["-m", "method_stitch.turn_scope_generator", "--config", str(out / "segment_level_note_maintainer.json"), "--overwrite"],
            ["-m", "method_stitch.segment_note_generator", "--config", str(out / "segment_level_note_maintainer.json"), "--output", str(out / "segment_level_notes.jsonl"), "--overwrite"],
            ["-m", "method_stitch.event_type_labeler", "-c", str(out / "event_type_labeler.json"), "--overwrite"],
            ["-m", "method_stitch.turn_level_note_generator", "-c", str(out / "turn_level_note_generator.json"), "--overwrite"],
            ["-m", "method_stitch.label_based_context_retrieval", "--config", str(out / "label_based_context_retrieval.json"), "--overwrite"],
        ]
        deadline = time.monotonic() + float(self.config.get("pipeline_timeout", 900))
        with (out / "pipeline.log").open("a", encoding="utf-8") as log:
            for command in commands:
                stage = command[1] if command[0] == "-m" else "import_check"
                log.write("COMMAND " + json.dumps(command) + "\n")
                log.flush()
                if command[0] == "-m":
                    # The pinned release's universal reader takes only path;
                    # upstream CLIs still call load_turns(dataset, path).
                    shim = (
                        "import sys,importlib.util; from pathlib import Path; "
                        "import came_bench.utils.io as io; original=io.load_turns; "
                        "io.load_turns=lambda *args: original(args[-1]); "
                        "module=sys.argv.pop(1); __spec__=importlib.util.find_spec(module); "
                        "__package__=module.rpartition('.')[0]; __file__=__spec__.origin; "
                        "source=Path(__file__).read_text(encoding='utf-8').replace('from __future__ import annotations',''); "
                        "exec(compile(source,__file__,'exec'),globals())"
                    )
                    command = ["-c", shim, *command[1:]]
                env = {
                    **os.environ,
                    "PYTHONPATH": str(self.upstream),
                    "PYTHONUTF8": "1",
                    "PYTHONIOENCODING": "utf-8",
                    "DSPY_CACHEDIR": str(out / "dspy_cache"),
                }
                for key in list(env):
                    if key.endswith(("_KEY","_TOKEN","_SECRET")):
                        env.pop(key)
                env["PYTHONUNBUFFERED"] = "1"
                env["OPENAI_MAX_RETRIES"] = "0"
                self._run_stage(stage, command, env, log, deadline)
        result = json.loads((out / "label_based_retrieval.json").read_text(encoding="utf-8"))
        questions = result.get("question_results", [])
        if len(questions) != 1:
            raise RuntimeError("official STITCH did not produce exactly one retrieval result")
        result = questions[0]
        view = dict(public)
        # Retrieval compresses dialogue, not the benchmark's native system
        # instructions/memory (e.g. Vita's rewrite-memory prompt).
        history = public["history"]
        view["history"] = [event for event in history[:-1] if event.get("role") == "system"] + history[-1:]
        view["retrieved_memories"] = result.get("node_selected_turn_details", [])
        view["semantic_candidates"] = result.get("embedding_candidate_turn_details", [])
        if self.journal is not None:
            self.journal.add("official_stitch", artifacts=str(out), result=result)
        return view, state

    def act(self, observation: Observation, repair: dict[str, Any] | None = None) -> Action:
        public = public_view(observation)
        if repair:
            public["repair"] = repair
        view, self.state = self.retrieve(public, self.state)
        action = self.model.json(  # type: ignore[return-value]
            "Execute the current request using the official STITCH retrieval result. Return one action. "
            + ACTION_SCHEMA
            + stop_hint(view)
            + tool_requirements(view),
            view,
            schema=action_schema(view),
        )
        if isinstance(action, dict):
            diagnostics = action.get("diagnostics")
            if not isinstance(diagnostics, dict):
                diagnostics = {}
            if not str(diagnostics.get("intent") or "").strip():
                last_user = next(
                    (event for event in reversed(view.get("history", [])) if event.get("role") == "user"),
                    {},
                )
                diagnostics["intent"] = str(last_user.get("content") or "respond to the user request")[:200]
            action["diagnostics"] = diagnostics
        return action  # type: ignore[return-value]
