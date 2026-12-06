"""
Benchmark: Pi-Bench | Commit: 4f545be5d289b28ff022d2904d455007358ed3b7
Upstream Hook: src/channels/test.py:TestChannel & third_party/nanobot/nanobot/agent/loop.py:AgentLoop
Decision Boundary: Provider Wrapper (preserves NanoBot tools, AppWorld, and /new memory archiving)
Visible Inputs: user messages, workspace files, offered AppWorld/file tool schemas (excludes task.yaml, hidden intents, judge)
Legal Outputs: ask | respond | tool
State Lifecycle: begin per task; /new archives MEMORY.md + HISTORY.md; workspace persists across episode task_order
Eval Reads: outputs/<model-id>/<user-id>/ transcripts, workspace artifacts, PROC/COMP
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import BenchmarkAdapter


class PiBenchAdapter(BenchmarkAdapter):
    benchmark_id = "pi"
    decision_boundary = "provider_wrapper"
    frozen_memory_config = {"nanobot_memory": True, "restrict_to_workspace": True}
    capabilities = ["ask", "respond", "tool"]

    def build_native_command(self, run_spec: dict[str, Any], out_dir: Path) -> list[str]:
        argv = [
            "pibench",
            "--model-id",
            str(run_spec["model_id"]),
            "--user-id",
            str(run_spec["user_id"]),
            "--run",
            str(run_spec.get("repeat_count", 1)),
        ]
        for task_id in run_spec.get("task_ids", []):
            argv.extend(["--task-id", str(task_id)])
        return argv
