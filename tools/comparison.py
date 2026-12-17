"""Frozen main panel and fail-closed verification of matched cells."""
from pathlib import Path
import json
import yaml


def read(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def panel(root):
    return read(root / "config/experiments/main/comparison.yaml")


def methods(root):
    spec = panel(root)
    ids = spec["baselines"] + spec["legacy"] + spec["candidates"]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate method on main panel")
    return ids


def samples(root, benchmark):
    directory = root / "config/cases"
    if benchmark == "pi":
        entries = [read(p) for p in sorted(directory.glob("pi_main_*.yaml"))]
    else:
        entries = read(directory / f"{benchmark}_main_cells.yaml")["cells"]
    if benchmark == "vita":
        entries = [dict(user=str(user), cases=[user]) for group in entries for user in group["cases"]]
    if not entries:
        raise ValueError("empty benchmark selection")
    seen = set()
    for row in entries:
        cases = [str(v) for v in row["cases"]]
        if not cases or len(set(cases)) != len(cases):
            raise ValueError("empty or duplicate cases")
        user = str(row.get("user") or cases[0])
        settings = {}
        if benchmark == "lifesim":
            settings["sequence_id"] = cases[0]
        if benchmark == "mempa":
            settings["persona_id"] = user
        if benchmark in ("lifesim", "mempa") and len(cases) != 1:
            raise ValueError("expected one native sequence or persona")
        key = (user, tuple(cases))
        if key in seen:
            raise ValueError("duplicate benchmark selection")
        seen.add(key)
        yield dict(benchmark=benchmark, user=user, cases=cases, settings=settings)


def expand(root, benchmarks, selected, model):
    seed = panel(root)["seed"]
    return [dict(row, method=m, model=model, seed=seed)
            for b in benchmarks for row in samples(root, b) for m in selected]


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def verify(root, matrix):
    """Never pool older runs, missing scores, or plans into a full-panel claim."""
    if matrix.get("experiment", "main") != "main":
        raise ValueError("expected main panel")
    model = matrix["model"]
    spec = panel(root)
    expected = expand(root, spec["benchmarks"], methods(root), model)
    def key(row):
        return (row["benchmark"], row["user"], tuple(row["cases"]), row["method"])
    pending = {key(r): r for r in expected}
    problems, matched = [], {}
    verified = 0
    for cell in matrix["cells"]:
        row = pending.pop(key(cell), None)
        if row is None:
            problems.append([cell["run_id"], "duplicate or outside panel"])
            continue
        folder = root / "results/main" / row["benchmark"] / row["method"]
        paths = list(folder.glob("*/" + cell["run_id"] + "/manifest.json"))
        if len(paths) != 1:
            problems.append([cell["run_id"], "missing or ambiguous manifest"])
            continue
        manifest = read_json(paths[0])
        attempt = paths[0].parent / "attempts" / manifest.get("attempt_id", "a01")
        worker = read_json(attempt / "worker_config.json")
        checks = read_json(attempt / "checks.json")
        scores = read_json(attempt / "scores.json")
        status = read_json(attempt / "status.json").get("stages", {}).get("worker", {})
        valid = (matrix.get("execute") and cell.get("exit_code") == 0
                 and status.get("status") in ("completed", "formal_passed")
                 and checks.get("status") == "passed" and checks.get("run_id") == cell["run_id"]
                 and bool(scores) and manifest.get("benchmark") == row["benchmark"]
                 and manifest.get("experiment") == "main" and cell.get("model") == model
                 and manifest.get("model_profile") == model and manifest.get("run_id") == cell["run_id"]
                 and manifest.get("method") == row["method"] and manifest.get("cases") == row["cases"]
                 and all(worker.get(k) == row[k] for k in ("user","cases","benchmark","method","seed"))
                 and all((worker.get("settings") or {}).get(k) == v for k,v in row["settings"].items()))
        if row["method"] in spec["candidates"]:
            valid = (valid and manifest.get("calibrated") and not manifest.get("disabled")
                     and manifest.get("strategies") == read(root / "config/methods" /
                                                           (row["method"]+".yaml"))["strategies"])
        signature = manifest.get("comparison_digest")
        if not valid or not signature or matched.setdefault(key(row)[:-1], signature) != signature:
            problems.append([cell["run_id"], "unverified evidence or unequal conditions"])
        else:
            verified += 1
    return dict(expected=len(expected), verified=verified,
                missing=list(pending), problems=problems,
                complete=not pending and not problems)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("matrix", type=Path)
    result = verify(Path(__file__).resolve().parents[1], read_json(parser.parse_args().matrix))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["complete"] else 1)
