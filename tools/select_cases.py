#!/usr/bin/env python3
"""Generate case-list YAML files from the pinned benchmark data.

This is a static selector: it reads local dataset files only and never starts a
benchmark or model. Run it after bootstrap_benchmarks.sh.
"""

from __future__ import annotations

import argparse
import json
from collections import OrderedDict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "resource/benchmarks"
CASES = ROOT / "config/cases"


def bench_root(name: str) -> Path:
    local = ROOT / name
    if local.exists():
        return local
    return SOURCE / name


def write(name: str, payload: dict) -> None:
    CASES.mkdir(parents=True, exist_ok=True)
    path = CASES / f"{name}.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(path)


def pi_cases() -> None:
    root = bench_root("Pi-Bench")
    for persona_dir in sorted((root / "data").iterdir()):
        episode = persona_dir / "episode.yaml"
        if not episode.exists():
            continue
        data = yaml.safe_load(episode.read_text(encoding="utf-8")) or {}
        ordered = [item["task_id"] for item in data.get("tasks", [])]
        persona = persona_dir.name
        write(f"pi_subset_{persona}", {"user": persona, "cases": ordered[:6]})
        write(f"pi_main_{persona}", {"user": persona, "cases": ordered})
        cells = [{"benchmark": "pi", "user": persona, "cases": ordered[:6]}]
        write(f"pi_subset_{persona}_cells", {"cells": cells})


def vita_cases() -> None:
    root = bench_root("VitaBench-2.0")
    tasks = json.loads((root / "data/vita/domains/personalization/tasks.json").read_text(encoding="utf-8"))
    all_users = [item["user_id"] for item in tasks]
    subset = ["U010122", "A891207", "B471882", "B865629", "D975700", "F360923", "J681677", "K585155"]
    dev = {"U202619"}
    main = [user for user in all_users if user not in dev]
    write("vita_subset", {"user": subset[0], "cases": subset})
    write("vita_main", {"user": main[0], "cases": main})
    write("vita_subset_cells", {"cells": [{"benchmark": "vita", "cases": subset}]})
    write("vita_main_cells", {"cells": [{"benchmark": "vita", "cases": main}]})


def lifesim_cases() -> None:
    root = bench_root("LifeSim")
    rows = [json.loads(line) for line in (root / "data/single_session/events.jsonl").read_text().splitlines()]
    subset_ids = [
        "event_childcare_154910448",
        "event_dining_26048991",
        "event_education_201818308",
        "event_elderlycare_15246257",
        "event_entertainment_50094292",
        "event_mental_health_310983391",
        "event_sport_health_357218472",
        "event_travel_314421839",
    ]
    by_theme: dict[str, list[dict]] = OrderedDict()
    for row in rows:
        by_theme.setdefault(row.get("theme"), []).append(row)
    main_rows: list[dict] = []
    for theme, items in by_theme.items():
        for row in items:
            if row["id"] == "event_childcare_37022754":
                continue
            main_rows.append(row)
            if sum(1 for item in main_rows if item.get("theme") == theme) >= 3:
                break
    write("lifesim_subset", {"user": "154910448", "cases": subset_ids})
    write("lifesim_main", {"user": "154910448", "cases": [row["id"] for row in main_rows]})
    cells = [
        {"benchmark": "lifesim", "user": str(row.get("user_id")), "cases": [row["id"]]}
        for row in rows
        if row["id"] in subset_ids
    ]
    write("lifesim_subset_cells", {"cells": cells})
    main_cells = [
        {"benchmark": "lifesim", "user": str(row.get("user_id")), "cases": [row["id"]]}
        for row in main_rows
    ]
    write("lifesim_main_cells", {"cells": main_cells})


def mempa_cases() -> None:
    write("mempa_subset", {"user": "user_a", "cases": ["user_a"]})
    write("mempa_main", {"user": "user_a", "cases": ["user_a", "user_c", "user_d"]})
    write(
        "mempa_main_cells",
        {"cells": [{"benchmark": "mempa", "user": user, "cases": [user]} for user in ["user_a", "user_c", "user_d"]]},
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", choices=["pi", "vita", "lifesim", "mempa", "all"], default="all")
    args = parser.parse_args()
    if args.benchmark in {"pi", "all"}:
        pi_cases()
    if args.benchmark in {"vita", "all"}:
        vita_cases()
    if args.benchmark in {"lifesim", "all"}:
        lifesim_cases()
    if args.benchmark in {"mempa", "all"}:
        mempa_cases()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
