"""
Benchmark: LifeSim | Commit: 44e3cb8fa26d296a9a29c663035ea7d2f7370272
Upstream Hook: src/agents/assistant_agent.py:AssistantAgent.respond & src/main_mp.py
Decision Boundary: Assistant Replacement (AssistantBridge returns native (intent, reply) tuple each turn)
Visible Inputs: dialogue_scene, public messages, preference dimension names only (excludes gold profile values, intent/sub_intents, emotion)
Legal Outputs: ask | respond (must populate diagnostics.intent for native IR/IC scoring)
State Lifecycle: reinit clears dialogue per event while preserving cross-event preference memory; single_session only (long_horizon excluded)
Eval Reads: simulation logs -> src/evaluation/eval.py -> src/evaluation/metric.py (IR_explicit/implicit, IC_explicit/implicit, NAT, COH, PA, EA, RR)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import BenchmarkAdapter


class LifeSimAdapter(BenchmarkAdapter):
    benchmark_id = "lifesim"
    decision_boundary = "assistant_replacement"
    frozen_memory_config = {"use_profile_memory": True, "use_key_info_memory": False}
    capabilities = ["ask", "respond"]

    def build_native_command(self, run_spec: dict[str, Any], out_dir: Path) -> list[str]:
        seq_ids = run_spec.get("seq_ids", [])
        argv = [
            "python",
            "src/main_mp.py",
            "--n_events_per_sequence",
            str(run_spec.get("n_events_per_sequence", 2)),
        ]
        if seq_ids:
            argv.extend(["--seq_ids", *[str(s) for s in seq_ids]])
        return argv
