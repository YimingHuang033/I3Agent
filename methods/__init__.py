"""I3Agent controller package.

The public surface is intentionally small:

- :class:`methods.base.Controller` is the process-side object that methods,
  RSI state and the JSONL RPC server share.
- :func:`methods.runtime.build_controller` builds one from YAML config.
- :mod:`methods.rpc` implements the worker <-> controller protocol.
- :mod:`methods.gateway` is the audited OpenAI-compatible model gateway.
"""

from .base import Action, ActionType, BlockedError, ContractError, Controller, HistoryEvent, Method, Observation
from .runtime import build_controller, build_method, initial_theta

__all__ = [
    "Action",
    "ActionType",
    "BlockedError",
    "ContractError",
    "Controller",
    "HistoryEvent",
    "Method",
    "Observation",
    "build_controller",
    "build_method",
    "initial_theta",
]
