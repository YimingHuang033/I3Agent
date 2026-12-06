"""
Benchmark: MemPABench | Commit: 45dea874cc5cf9dad4bec5646cd2456eaab5bc3a
Upstream Hook: pa/agent/loop.py:AgentLoop._run_agent_loop & harness/pa_factory.py:RecordingPA.process_direct_message
Decision Boundary: Provider Wrapper (preserves native IX_* interaction-setting tools, checkpoint cloning, world tools)
Visible Inputs: public session/probe messages, offered IX_* & world tools (excludes simulator prompt, persona matrix, resolved_gt, self-report)
Legal Outputs: ask | respond | tool (including IX_* settings) | wait (native suppress on proactive outreach probes)
State Lifecycle: mainline read_write/commit; probes strictly checkpoint -> read_only -> restore & discard (mainline hash invariant)
Eval Reads: workspace/runs/<run_id>/ transcripts, metrics/llm__*.json (PSA, CS, PET, BRS, PRS)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import BenchmarkAdapter


class MemPAAdapter(BenchmarkAdapter):
    benchmark_id = "mempa"
    decision_boundary = "provider_wrapper"
    frozen_memory_config = {"memory_condition": "nanobot_file_memory", "checkpoint_protocol": True}
    capabilities = ["ask", "respond", "tool", "wait"]

    def build_native_command(self, run_spec: dict[str, Any], out_dir: Path) -> list[str]:
        argv = [
            "uv",
            "run",
            "mempabench",
            "run",
            "--run-id",
            str(run_spec["run_id"]),
            "--persona-id",
            str(run_spec["persona_id"]),
            "--memory-condition",
            str(self.frozen_memory_config["memory_condition"]),
        ]
        if run_spec.get("acc_list"):
            argv.extend(["--acc-list", str(run_spec["acc_list"])])
        else:
            argv.extend(["--acc-range", str(run_spec.get("acc_range", "1-108"))])
        return argv
