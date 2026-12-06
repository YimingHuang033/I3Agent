"""REVOIR baseline: joint intent particles + question/action/correction value."""

from __future__ import annotations

from .voi import VoiMethod


class RevoirMethod(VoiMethod):
    method_id = "revoir"
    use_revoir = True
