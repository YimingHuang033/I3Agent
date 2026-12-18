from pathlib import Path
from collections import defaultdict

from methods.runtime import METHODS
from methods.i3 import V1_POLICIES
from tools.comparison import expand, methods, panel, verify

ROOT = Path(__file__).resolve().parents[2]


def test_frozen_panel_includes_every_method_once_per_group():
    ids = methods(ROOT)
    assert set(V1_POLICIES) == {"ours_full_scope", "ours_full_value"}
    assert not set(ids).intersection(V1_POLICIES)
    assert set(ids) | set(V1_POLICIES) == set(METHODS) | {"native"}
    grouped = defaultdict(list)
    cells = expand(ROOT, panel(ROOT)["benchmarks"], ids, "offline")
    for row in cells:
        key = row["benchmark"],row["user"],tuple(row["cases"])
        grouped[key].append(row["method"])
        if row["benchmark"] == "mempa":
            assert row["settings"]["persona_id"] == row["user"]
        if row["benchmark"] == "lifesim":
            assert row["settings"]["sequence_id"] == row["cases"][0]
    assert all(v == ids for v in grouped.values())
    assert len(grouped) == 87 and len(cells) == 957
    audit = verify(ROOT, {"model":"offline","cells":[]})
    assert not audit["complete"] and len(audit["missing"]) == len(cells)
