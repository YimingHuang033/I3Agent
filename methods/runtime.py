"""Build methods/controllers from config."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

from .base import Controller, Method
from .comparators import DirectMethod, StateForgeRevoirMethod
from .core import Journal, Model
from .i3 import FullMethod, PartialMethod, ScopeMethod, ValueMethod
from .ours import OursMethod
from .revoir import RevoirMethod
from .rsi import RsiUpdater, initial_theta
from .stateforge import StateForgeMethod
from .stitch import StitchMethod
from .stitch_official import StitchOfficialMethod
from .voi import VoiMethod

METHODS: dict[str, type[Method]] = {
    "direct": DirectMethod,
    "stateforge_revoir": StateForgeRevoirMethod,
    "stateforge": StateForgeMethod,
    "voi": VoiMethod,
    "revoir": RevoirMethod,
    "ours": OursMethod,
    "ours_full": FullMethod,
    "ours_full_scope": ScopeMethod,
    "ours_full_value": ValueMethod,
    "ours_partial": PartialMethod,
    "stitch": StitchMethod,
    "stitch_official": StitchOfficialMethod,
}


def load_yaml(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data or {}


def merge(*layers: dict[str, Any] | None) -> dict[str, Any]:
    """Deep-merge dictionaries; later layers win."""

    result: dict[str, Any] = {}
    for layer in layers:
        if not layer:
            continue
        for key, value in layer.items():
            if isinstance(value, dict) and isinstance(result.get(key), dict):
                result[key] = merge(result[key], value)
            else:
                result[key] = copy.deepcopy(value)
    return result


def build_method(
    method_id: str,
    *,
    method_config: dict[str, Any] | None = None,
    model_config: dict[str, Any],
    journal: Journal | None = None,
    role: str = "actor",
) -> Method:
    if method_id == "native":
        raise ValueError("native is executed by the benchmark worker, not the controller")
    try:
        method_class = METHODS[method_id]
    except KeyError as error:
        raise ValueError(f"unknown method: {method_id!r}; choose from {sorted(METHODS)}") from error
    config = copy.deepcopy(method_config or {})
    model_config = copy.deepcopy(model_config)
    if config.get("gateway_url"):
        model_config["base_url"] = config["gateway_url"]
    model_config.setdefault("max_tokens", 4096)
    model = Model(model_config, journal, role=role)
    return method_class(model, config, journal)


def build_controller(
    *,
    method_id: str,
    method_config: dict[str, Any] | None = None,
    model_config: dict[str, Any],
    journal: Journal | None = None,
    theta: dict[str, Any] | None = None,
    enable_rsi: bool = False,
) -> Controller:
    method = build_method(
        method_id,
        method_config=method_config,
        model_config=model_config,
        journal=journal,
    )
    rsi = None
    if enable_rsi:
        rsi_model_config = copy.deepcopy(model_config)
        if (method_config or {}).get("gateway_url"):
            rsi_model_config["base_url"] = (method_config or {})["gateway_url"]
        rsi = RsiUpdater(Model(rsi_model_config, journal, role="rsi"), method_config, journal)
    return Controller(
        method,
        rsi_updater=rsi,
        theta=copy.deepcopy(theta or initial_theta()),
        journal=journal,
    )
