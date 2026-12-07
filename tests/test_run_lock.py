import json
import subprocess
import sys
from pathlib import Path

import pytest

from methods.run_lock import attempt_lock, terminal_smoke_exit


def test_attempt_lock_serializes_processes(tmp_path):
    code = "from pathlib import Path; from methods.run_lock import attempt_lock; import sys\nwith attempt_lock(Path(sys.argv[1])): print('acquired', flush=True)"
    with attempt_lock(tmp_path):
        child = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdout=subprocess.PIPE, cwd=Path(__file__).resolve().parents[1])
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                child.wait(timeout=0.3)
        except BaseException:
            child.kill()
            child.wait()
            raise
    stdout, _ = child.communicate(timeout=5)
    assert child.returncode == 0
    assert stdout.strip() == b"acquired"


def test_only_verified_completion_can_be_reused(tmp_path):
    assert terminal_smoke_exit(tmp_path) is None
    path = tmp_path / "status.json"
    path.write_text(json.dumps({"stages": {"worker": {"status": "completed", "exit_code": 0}}}))
    with pytest.raises(RuntimeError, match="no passing checks"):
        terminal_smoke_exit(tmp_path)
    (tmp_path / "checks.json").write_text('{"status":"passed"}')
    assert terminal_smoke_exit(tmp_path) == 0
    (tmp_path / "checks.json").write_text('{"status":"failed"}')
    with pytest.raises(RuntimeError):
        terminal_smoke_exit(tmp_path)
    path.write_text(json.dumps({"stages": {"worker": {"status": "failed", "exit_code": 7}}}))
    assert terminal_smoke_exit(tmp_path) == 7
    path.write_text(json.dumps({"stages": {"worker": {"status": "interrupted"}}}))
    assert terminal_smoke_exit(tmp_path) == 1
