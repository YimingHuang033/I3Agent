import json
import sys

import pytest

from scripts import check_lifesim_smoke


def test_failed_recheck_replaces_old_pass(tmp_path, monkeypatch):
    (tmp_path / "checks.json").write_text('{"status":"passed"}')
    monkeypatch.setattr(sys, "argv", ["check", "--attempt", str(tmp_path)])

    def fail_verification(attempt):
        raise ValueError("native score mismatch")

    monkeypatch.setattr(check_lifesim_smoke, "verify", fail_verification)
    with pytest.raises(ValueError, match="native score mismatch"):
        check_lifesim_smoke.main()
    result = json.loads((tmp_path / "checks.json").read_text())
    assert result["status"] == "failed"
    assert "native score mismatch" in result["error"]
