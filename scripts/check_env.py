#!/usr/bin/env python3
"""Environment preflight for the I3Agent controller.

This script never starts a benchmark or calls a model. It only reports whether
the controller, benchmark checkouts, model endpoints and optional upstreams are
present. Missing items are reported as ``blocked``; they do not crash the
controller.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ["Pi-Bench", "VitaBench-2.0", "MemPABench", "LifeSim"]
EXPECTED_COMMITS = {
    "Pi-Bench": "4f545be5d289b28ff022d2904d455007358ed3b7",
    "VitaBench-2.0": "f60169e89f30499cb7883f3dad76bd03facc908d",
    "MemPABench": "45dea874cc5cf9dad4bec5646cd2456eaab5bc3a",
    "LifeSim": "44e3cb8fa26d296a9a29c663035ea7d2f7370272",
}


def check(name: str, status: str, detail: str = "", fix: str = "") -> dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def run_command(command: list[str], timeout: int = 10) -> tuple[int, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return result.returncode, (result.stdout + result.stderr).strip()
    except Exception as error:
        return 127, f"{type(error).__name__}: {error}"


def env_placeholders(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, str):
        if value.startswith("${") and value.endswith("}"):
            found.add(value[2:-1])
    elif isinstance(value, dict):
        for item in value.values():
            found |= env_placeholders(item)
    elif isinstance(value, list):
        for item in value:
            found |= env_placeholders(item)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--strict", action="store_true", help="exit 1 if any item is blocked")
    args = parser.parse_args()

    checks: list[dict[str, Any]] = []
    checks.append(
        check(
            "controller_python",
            "ok" if sys.version_info >= (3, 11) else "blocked",
            sys.version.split()[0],
            "use Python >=3.11 for the controller",
        )
    )
    for binary in ("git", "uv", "docker"):
        path = shutil.which(binary)
        checks.append(
            check(
                f"binary:{binary}",
                "ok" if path else ("warn" if binary == "docker" else "blocked"),
                path or "not found",
                f"install {binary}",
            )
        )

    for name in BENCHMARKS:
        path = ROOT / name
        if not path.exists():
            checks.append(
                check(
                    f"benchmark:{name}",
                    "blocked",
                    f"{path} not found",
                    "run scripts/bootstrap_benchmarks.sh",
                )
            )
            continue
        code, head = run_command(["git", "-C", str(path), "rev-parse", "HEAD"])
        if code != 0:
            checks.append(check(f"benchmark:{name}", "warn", "not a git checkout", "verify the copy"))
        elif head != EXPECTED_COMMITS[name]:
            checks.append(
                check(
                    f"benchmark:{name}",
                    "blocked",
                    f"HEAD {head} != {EXPECTED_COMMITS[name]}",
                    "checkout the pinned commit",
                )
            )
        else:
            checks.append(check(f"benchmark:{name}", "ok", head[:12]))

    lock_path = ROOT / "config/upstream.lock.json"
    checks.append(
        check(
            "upstream.lock",
            "ok" if lock_path.exists() else "blocked",
            str(lock_path),
            "create config/upstream.lock.json",
        )
    )
    models_path = ROOT / "config/models/default.yaml"
    if models_path.exists():
        models = yaml.safe_load(models_path.read_text(encoding="utf-8")) or {}
        missing = sorted(name for name in env_placeholders(models) if not os.environ.get(name))
        checks.append(
            check(
                "model_env",
                "blocked" if missing else "ok",
                "missing: " + ", ".join(missing) if missing else "all placeholders set",
                "export the missing variables",
            )
        )
    else:
        checks.append(check("model_env", "blocked", f"{models_path} not found", "create the model profile"))

    vita_models = ROOT / "VitaBench-2.0/src/vita/models.yaml"
    checks.append(
        check(
            "vita_models",
            "ok" if vita_models.exists() else "blocked",
            str(vita_models),
            "cp src/vita/models.yaml.example src/vita/models.yaml and fill endpoints",
        )
    )

    embedding = ROOT / "vendor/models/Qwen3-Embedding-0.6B"
    checks.append(
        check(
            "lifesim_embedding",
            "ok" if embedding.exists() else "blocked",
            str(embedding),
            "download Qwen3-Embedding-0.6B under vendor/models/",
        )
    )

    stitch = ROOT / "vendor/stitch"
    stitch_python = ROOT / "vendor/stitch-venv/bin/python"
    checks.append(
        check(
            "stitch_upstream",
            "ok" if stitch.exists() and stitch_python.exists() else "blocked",
            f"{stitch} / {stitch_python}",
            "install pinned STITCH commit and its venv under vendor/",
        )
    )

    if shutil.which("docker"):
        code, output = run_command(["docker", "image", "inspect", "zzzhr97/pi-bench:latest"])
        checks.append(
            check(
                "pi_docker_image",
                "ok" if code == 0 else "blocked",
                "zzzhr97/pi-bench:latest" if code == 0 else "image not present",
                "docker pull zzzhr97/pi-bench:latest and pin its digest",
            )
        )

    blocked = [item for item in checks if item["status"] == "blocked"]
    report = {
        "root": str(ROOT),
        "python": sys.version,
        "blocked_count": len(blocked),
        "checks": checks,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        width = max(len(item["name"]) for item in checks)
        for item in checks:
            print(f"{item['status']:>8}  {item['name']:<{width}}  {item['detail']}")
            if item["status"] != "ok" and item["fix"]:
                print(f"          -> {item['fix']}")
        print(f"\nblocked: {len(blocked)}")
    return 1 if args.strict and blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
