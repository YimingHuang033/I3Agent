"""
Benchmark: VitaBench-2.0 | Commit: f60169e89f30499cb7883f3dad76bd03facc908d
Upstream Hook: src/vita/agent/personalization_agent.py:PersonalizationAgent (inherited generate_next_message)
Decision Boundary: Assistant Subclass (preserves service tool schemas, subtask order, reset_state, process_interactions)
Visible Inputs: user account profile, memory.read(query), public subtask messages & tool outputs (excludes rubric/gold)
Legal Outputs: ask | respond | tool
State Lifecycle: reset_state per subtask while retaining memory; separate public feedback collector feeds RSI (not preset interactions)
Eval Reads: data/simulations/ JSON, subtask reward, user-level aggregate (evaluation-type=trajectory)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import BenchmarkAdapter


class VitaBenchAdapter(BenchmarkAdapter):
    benchmark_id = "vita"
    decision_boundary = "assistant_subclass"
    frozen_memory_config = {"memory_type": "rewrite", "evaluation_type": "trajectory"}
    capabilities = ["ask", "respond", "tool"]

    def build_native_command(self, run_spec: dict[str, Any], out_dir: Path) -> list[str]:
        task_ids = run_spec.get("task_ids", [])
        argv = [
            "vita",
            "run",
            "--domain",
            str(run_spec.get("domain", "personalization")),
            "--memory-type",
            str(self.frozen_memory_config["memory_type"]),
            "--evaluation-type",
            str(self.frozen_memory_config["evaluation_type"]),
            "--save-to",
            str(out_dir / "native" / "simulations"),
        ]
        if task_ids:
            argv.extend(["--task-ids", *[str(x) for x in task_ids]])
        return argv
