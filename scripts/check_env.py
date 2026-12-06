#!/usr/bin/env python3
"""Environment readiness preflight checker (no model API calls)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path


def check_environment(root: Path, lock_path: Path) -> dict:
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    report: dict = {"root": str(root), "repos": {}, "env_vars": {}, "binaries": {}, "status": "ready"}

    for repo_name in ("Pi-Bench", "VitaBench-2.0", "MemPABench", "LifeSim"):
        repo_dir = root / repo_name
        exists = repo_dir.is_dir()
        report["repos"][repo_name] = {
            "present": exists,
            "expected_commit": lock.get(repo_name, {}).get("commit"),
            "status": "ok" if exists else "blocked",
        }
        if not exists:
            report["status"] = "blocked"

    stitch_dir = root / lock.get("STITCH", {}).get("vendor_path", "vendor/stitch")
    report["repos"]["STITCH"] = {
        "present": stitch_dir.is_dir(),
        "expected_commit": lock.get("STITCH", {}).get("commit"),
        "status": "ok" if stitch_dir.is_dir() else "blocked",
    }

    for var in ("ACTOR_BASE_URL", "ACTOR_MODEL", "ACTOR_API_KEY", "USER_API_KEY", "JUDGE_API_KEY", "LIFESIM_EMBEDDING_PATH"):
        present = bool(os.environ.get(var))
        report["env_vars"][var] = "present" if present else "missing"
        if not present:
            report["status"] = "blocked"

    for binary in ("python3", "git", "uv", "docker"):
        report["binaries"][binary] = shutil.which(binary) is not None

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="I3Agent preflight environment checker")
    parser.add_argument("--root", default=".", help="I3Agent project root")
    parser.add_argument("--lock", default="config/upstream.lock.json", help="Path to upstream.lock.json")
    parser.add_argument("--models", default="config/models/default.yaml", help="Model config path")
    args = parser.parse_args()

    result = check_environment(Path(args.root).resolve(), Path(args.lock).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
