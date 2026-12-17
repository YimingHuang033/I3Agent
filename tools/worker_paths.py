"""Resolve the same interpreter during preflight and actual worker launch."""
import os
from pathlib import Path


def worker_interpreter(root: Path, benchmark: str, configured=None) -> Path:
    default = Path(".venvs") / benchmark / "bin/python"
    path = Path(configured or default)
    external = os.environ.get("I3_Q4_WORKERS")
    if external and path == default:
        path = Path(external) / benchmark / "bin/python"
    if os.name == "nt" and path.parts[-2:] == ("bin", "python"):
        path = path.parent.parent / "Scripts/python.exe"
    return path if path.is_absolute() else root / path
