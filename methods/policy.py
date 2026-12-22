"""Shared planning utilities for the four baselines and ``ours``.

These are benchmark-agnostic. Workers only supply public observations; all
planning predictions are internal and never become observed user facts.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from .base import Action, ContractError, validate_action

ACTION_SCHEMA = (
    'Return one action JSON: {"type":"ask|respond|tool|wait", "text":"user-facing text", '
    '"name":"tool name if type=tool", "arguments":{}, "diagnostics":{"intent":"estimated intent"}}. '
    "Use only offered capabilities and tool schemas. Never claim a tool ran unless it did. "
    "For tool actions, copy the tool name exactly and include every required argument from that "
    "tool's parameters schema. "
    "If the native system instructions define an end-of-conversation token, include that token "
    "exactly in text when the user's request is satisfied; otherwise keep the conversation open."
)


def needs_intent(public: dict[str, Any]) -> bool:
    """LifeSim's native hook needs an estimated intent on every assistant turn."""
    return (public.get("context") or {}).get("benchmark") == "lifesim"


def tool_requirements(public: dict[str, Any]) -> str:
    rows = []
    for tool in public.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        function = tool.get("function") if tool.get("type") == "function" else tool
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            continue
        parameters = function.get("parameters") or {}
        required = [str(key) for key in (parameters.get("required") or [])]
        if required:
            rows.append(f"{function['name']} requires {', '.join(required)}")
    return (" Tool requirements: " + "; ".join(rows) + ".") if rows else ""


def stop_hint(public: dict[str, Any]) -> str:
    """Native VitaBench only ends on this token; weak models need it spelled out."""
    if (public.get("context") or {}).get("benchmark") == "vita":
        return (
            " VitaBench protocol: when the user's request is fully satisfied, append "
            "###STOP### to text and do not call another tool afterwards."
        )
    return ""


def action_schema(public: dict[str, Any], *, require_intent: bool | None = None) -> dict[str, Any]:
    """Constrained decoding for a single action.

    Weak local models otherwise emit an offered-but-unavailable type (for
    example ``wait`` on LifeSim) and burn the one repair attempt on the same
    sample. The enum keeps ``type`` inside the observation's capabilities;
    semantic checks (non-empty text, known tool name) stay in validate_action.
    """
    capabilities = [
        item for item in (public.get("capabilities") or [])
        if item in {"ask", "respond", "tool", "wait"}
    ] or ["respond"]
    available_tools = sorted(
        str((tool.get("function") or {}).get("name"))
        for tool in (public.get("tools") or [])
        if isinstance(tool, dict) and isinstance(tool.get("function"), dict)
        and isinstance((tool.get("function") or {}).get("name"), str)
    )
    if require_intent is None:
        require_intent = needs_intent(public)
    diagnostics: dict[str, Any] = {"type": "object", "additionalProperties": True}
    required = ["type", "text"]
    if available_tools:
        # Tool environments: make the tool name part of constrained decoding.
        # Non-tool actions may carry it harmlessly; validate_action ignores it.
        required.append("name")
    if require_intent:
        diagnostics = {
            "type": "object",
            "properties": {"intent": {"type": "string"}},
            "required": ["intent"],
            "additionalProperties": True,
        }
        required.append("diagnostics")
    return {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": capabilities},
            "text": {"type": "string", "minLength": 1},
            "name": (
                {"type": "string", "enum": available_tools}
                if available_tools
                else {"type": "string"}
            ),
            "arguments": {"type": "object", "additionalProperties": True},
            "diagnostics": diagnostics,
        },
        "required": required,
        "additionalProperties": False,
    }


def distribution(values: list[float]) -> list[float]:
    xs = [float(x) for x in values]
    if not xs or any(not math.isfinite(x) or x < 0 for x in xs) or sum(xs) <= 0:
        raise ValueError("invalid probability distribution")
    total = sum(xs)
    return [x / total for x in xs]


def expected(utilities: list[float], weights: list[float]) -> float:
    if len(utilities) != len(weights):
        raise ValueError("utility/belief size mismatch")
    xs = [float(x) for x in utilities]
    if any(not math.isfinite(x) or x < 0 or x > 1 for x in xs):
        raise ValueError("utility outside [0,1]")
    return sum(x * w for x, w in zip(xs, weights))


def prune_dependencies(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A revoked premise invalidates derived conclusions transitively."""

    items = copy.deepcopy(items)
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ContractError("state item id must be a string")
        dependencies = item.get("depends_on", [])
        if not isinstance(dependencies, list) or not all(isinstance(dep, str) for dep in dependencies):
            raise ContractError("state depends_on must be a list of item ID strings")
    ids = {x["id"] for x in items}
    if len(ids) != len(items):
        raise ValueError("duplicate state item id")
    changed = True
    while changed:
        active = {x["id"] for x in items if x.get("active", True)}
        changed = False
        for item in items:
            if item.get("active", True) and any(dep not in active for dep in item.get("depends_on", [])):
                item["active"] = False
                changed = True
    return items


def fold(
    model: Any,
    public: dict[str, Any],
    state: dict[str, Any],
    *,
    applicability: bool = False,
    ablate: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Fold public conversation into evidence-grounded state items."""

    if applicability:
        prompt = (
            "Track evidence-grounded alternative applicability explanations: persistent default, "
            "one-off exception, scoped rule, revocation, other context, or unknown. Preserve "
            "competing supported interpretations rather than treating latest text as universally binding. "
        )
    else:
        prompt = (
            "Fold the observed conversation into the single currently active intent state. "
            "Replace/revoke obsolete items; distinguish explicit requirements from derived conclusions. "
        )
    prompt += (
        'Return {"items":[{"id":"stable ID","text":"...","active":true,"source_ids":["e1"],'
        '"scope":"...","revision_of":[],"depends_on":[]}],'
        '"interpretations":[{"text":"...","source_ids":["e1"],"scope":"...","revision":"..."}]}. '
        "Only cite observed event IDs; never cite hypothetical replies. "
        "revision_of and depends_on contain state item ID strings, never nested objects."
    )
    if applicability and public.get("revision_rules"):
        prompt += " " + public["revision_rules"]
    visible = {event.get("id") for event in public.get("history", []) if event.get("id")}
    request: dict[str, Any] = {
        "public": public,
        "previous": state.get("representation", {}),
        "allowed_source_ids": sorted(visible),
    }
    # Enforce the existing state contract at generation, without dropping or
    # stringifying malformed dependencies (which would change revocation).
    string_list = {"type": "array", "items": {"type": "string"}}
    sources = {"type": "array", "minItems": 1, "items": {"type": "string"}}
    if visible:
        sources["items"]["enum"] = sorted(visible)
    item_schema = {
        "type": "object",
        "properties": {
            "id": {"type": "string"}, "text": {"type": "string"},
            "active": {"type": "boolean"}, "source_ids": sources,
            "scope": {"type": "string"}, "revision_of": string_list,
            "depends_on": string_list,
        },
        "required": ["id", "text", "active", "source_ids", "scope", "revision_of", "depends_on"],
        "additionalProperties": False,
    }
    if applicability and public.get("i3_evidence"):
        from .i3.revision import evidence_schema
        fields = evidence_schema()
        item_schema["properties"].update(fields)
        item_schema["required"].extend(fields)
    interpretation_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string"}, "source_ids": sources,
            "scope": {"type": "string"}, "revision": {"type": "string"},
        },
        "required": ["text", "source_ids", "scope", "revision"],
        "additionalProperties": False,
    }
    response_schema = {
        "type": "object",
        "properties": {
            "items": {"type": "array", "items": item_schema},
            "interpretations": {"type": "array", "items": interpretation_schema},
        },
        "required": ["items", "interpretations"], "additionalProperties": False,
    }
    for attempt in range(2):
        result = model.json(prompt, request, schema=response_schema, max_tokens=8192)
        items = list(result.get("items", [])) + list(result.get("interpretations", []))
        invalid = [
            item
            for item in items
            if not isinstance(item, dict)
            or not isinstance(item.get("source_ids"), list)
            or not item["source_ids"]
            or not all(isinstance(source, str) for source in item["source_ids"])
            or not set(item["source_ids"]) <= visible
        ]
        for item in result.get("items", []):
            if not isinstance(item, dict):
                continue
            if (
                not isinstance(item.get("id"), str)
                or not isinstance(item.get("active"), bool)
                or any(
                    not isinstance(item.get(key, []), list)
                    or not all(isinstance(value, str) for value in item.get(key, []))
                    for key in ("depends_on", "revision_of")
                )
            ):
                invalid.append(item)
        if applicability and public.get("i3_evidence") and not invalid:
            entries = result.get("items", [])
            by_id = {row["id"]: row for row in entries}
            if len(by_id) != len(entries):
                invalid.append("Give each claim a unique id. Do not repeat the example label.")
            for row in entries:
                if (not fields.keys() <= row.keys() or not row["id"].strip()
                        or not set(row["choice_ids"]) <= set(row["source_ids"])
                        or not set(row["depends_on"] + row["revision_of"]) <= by_id.keys()
                        or row["id"] in row["depends_on"] + row["revision_of"]):
                    invalid.append(row)
        if not invalid:
            break
        if attempt:
            raise ContractError("invalid state structure or ungrounded evidence after one repair")
        request = {
            **request,
            "invalid_items": invalid,
            "instruction": (
                "Regenerate grounded state. Cite ONLY allowed_source_ids; omit unsupported "
                "items instead of inventing sources. Use string IDs in id, revision_of and "
                "depends_on; active must be a JSON boolean."
            ),
        }
    for item in list(result.get("items", [])) + list(result.get("interpretations", [])):
        for key in ablate:
            item.pop(key, None)
    if not (applicability and public.get("i3_evidence")):
        result["items"] = prune_dependencies(list(result.get("items", [])))
    if not applicability:
        result.pop("interpretations", None)
    return result


def propose_actions(
    model: Any,
    public: dict[str, Any],
    belief: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    k = int(config.get("actions", 2))
    action_view = copy.deepcopy(public)
    action_view["capabilities"] = [c for c in public.get("capabilities", []) if c != "ask"]
    schema = ACTION_SCHEMA.replace("Return one action JSON:", "Each candidate action has this shape:")
    schema = schema.replace("ask|respond|tool|wait", "|".join(action_view["capabilities"]))
    candidate = action_schema(action_view, require_intent=False)
    # Wait needs no text. A mixed tool/text response is checked by validate_action
    # before scoring, without forcing a fictitious tool name on a plain response.
    candidate["required"] = ["type"]
    if action_view["capabilities"] == ["respond"]:
        candidate["required"].append("text")
    if action_view["capabilities"] == ["tool"]:
        candidate["required"].extend(["name", "arguments"])
    if "tool" not in action_view["capabilities"]:
        candidate["properties"].pop("arguments")
        candidate["properties"].pop("name")
    response_schema = {
        "type": "object",
        "properties": {
            "actions": {
                "type": "array", "minItems": 1, "maxItems": k,
                "items": candidate,
            },
        },
        "required": ["actions"],
        "additionalProperties": False,
    }
    prompt = (
        f"Propose {k} distinct concrete candidate assistance actions, including safe compromises "
        f"where useful. Do not ask here. Return {{\"actions\":[action,...]}}. " + schema
        + stop_hint(public)
        + tool_requirements(public)
    )
    request: dict[str, Any] = {"public": action_view, "belief": belief}
    for attempt in range(2):
        result = model.json(prompt, request, schema=response_schema, max_tokens=2048)
        try:
            actions = list(result["actions"])[:k]
            if not actions:
                raise ValueError("no candidate actions")
            for action in actions:
                validate_action(action, action_view)
            return actions
        except (ValueError, KeyError, TypeError, ContractError) as error:
            if attempt:
                raise
            request = {
                **request,
                "invalid_candidates": result,
                "validation_error": str(error),
                "instruction": "Regenerate candidates obeying the offered action types and tools exactly.",
            }
    raise ContractError("unreachable")


def reward(
    model: Any,
    public: dict[str, Any],
    belief: list[dict[str, Any]],
    action: dict[str, Any],
) -> tuple[float, list[float]]:
    count = len(belief)
    if not count:
        raise ValueError("no belief hypotheses to score")
    schema = {
        "type": "object",
        "properties": {
            "utilities": {
                "type": "array",
                "minItems": count,
                "maxItems": count,
                "items": {"type": "number", "minimum": 0, "maximum": 1},
            },
        },
        "required": ["utilities"],
        "additionalProperties": False,
    }
    request: dict[str, Any] = {"public": public, "hypotheses": belief, "action": action}
    prompt = (
        "Estimate internal goal satisfaction of this action for each hypothetical intent, [0,1]. "
        "These are planning estimates, NOT benchmark scores. Consider public tools/state; do not "
        f'claim execution occurred. Return exactly one number per hypothesis: {{"utilities":[{count} numbers]}}.'
    )
    for attempt in range(2):
        result = model.json(prompt, request, schema=schema, max_tokens=1024)
        utilities = result.get("utilities")
        if (
            isinstance(utilities, list)
            and len(utilities) == count
            and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in utilities)
        ):
            return expected(utilities, [b["weight"] for b in belief]), [float(value) for value in utilities]
        if attempt:
            raise ValueError(f"utility count mismatch: expected {count}, got {utilities!r}")
        request = {
            **request,
            "invalid_response": result,
            "instruction": f"Return exactly {count} numbers in utilities, one per hypothesis, within [0,1].",
        }
    raise ValueError("unreachable")


def best_action(
    model: Any,
    public: dict[str, Any],
    belief: list[dict[str, Any]],
    config: dict[str, Any],
) -> tuple[tuple[float, dict[str, Any], list[float]], list[tuple[float, dict[str, Any], list[float]]]]:
    candidates = propose_actions(model, public, belief, config)
    scored: list[tuple[float, dict[str, Any], list[float]]] = []
    for action in candidates:
        value, utilities = reward(model, public, belief, action)
        scored.append((value - float(config.get("action_cost", 0.0)), action, utilities))
    return max(scored, key=lambda item: item[0]), scored


def beliefs(
    model: Any,
    public: dict[str, Any],
    previous: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    n = int(config.get("hypotheses", 3))
    hypothesis_schema = {
        "type": "object",
        "properties": {
            "hypotheses": {
                "type": "array",
                "minItems": 1,
                "maxItems": n,
                "items": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["hypotheses"],
        "additionalProperties": False,
    }
    proposed = model.json(
        f"Propose at most {n} distinct plausible natural-language user intent hypotheses. "
        "Retain/refine/drop old hypotheses using observed conversation. "
        'Return {"hypotheses":[{"text":"..."}]}.',
        {"public": public, "previous": previous},
        schema=hypothesis_schema,
        max_tokens=2048,
    )["hypotheses"][:n]
    if not proposed:
        raise ValueError("no hypotheses")
    count = len(proposed)
    score_schema = {
        "type": "object",
        "properties": {
            "scores": {
                "type": "array",
                "minItems": count,
                "maxItems": count,
                "items": {"type": "number", "minimum": 0, "maximum": 10},
            },
        },
        "required": ["scores"],
        "additionalProperties": False,
    }
    score_request: dict[str, Any] = {"public": public, "hypotheses": proposed}
    for attempt in range(2):
        collected = model.json(
            "Rate consistency of each hypothesis against OBSERVED evidence on [0,10]. "
            f'Return exactly one number per hypothesis: {{"scores":[{count} numbers]}}.',
            score_request,
            schema=score_schema,
            max_tokens=1024,
        ).get("scores")
        if (
            isinstance(collected, list)
            and len(collected) == count
            and all(isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= float(value) <= 10 for value in collected)
        ):
            scores = collected
            break
        if attempt:
            raise ValueError(f"invalid belief scores: expected {count}, got {collected!r}")
        score_request = {
            **score_request,
            "invalid_response": collected,
            "instruction": f"Return exactly {count} numbers in scores, one per hypothesis, within [0,10].",
        }
    weights = distribution([math.exp(float(x) - max(scores)) for x in scores])
    return [dict(hypothesis, weight=weight) for hypothesis, weight in zip(proposed, weights)]


def hypothetical(public: dict[str, Any], action: dict[str, Any], reply: str) -> dict[str, Any]:
    new = copy.deepcopy(public)
    new["history"] = list(new.get("history", [])) + [
        {"role": "assistant", "content": action.get("text", ""), "action": action},
        {"role": "user", "content": reply, "hypothetical": True},
    ]
    return new


def lookahead(
    model: Any,
    public: dict[str, Any],
    belief: list[dict[str, Any]],
    action: dict[str, Any],
    config: dict[str, Any],
    *,
    correction: bool = False,
) -> tuple[float, list[dict[str, Any]]]:
    total = 0.0
    branches: list[dict[str, Any]] = []
    def evaluate(hypothesis):
        forecast = model.json(
            "Predict user feedback under this HYPOTHETICAL intent using public context only. "
            'Return {"reply":"...","terminate":false}. '
            + ("The user may accept/end or correct this assistance. " if correction else "Answer the clarification; do not terminate."),
            {"public": public, "hypothetical_intent": hypothesis["text"], "action": action},
            schema={
                "type": "object",
                "properties": {
                    "reply": {"type": "string"},
                    "terminate": {"type": "boolean"},
                },
                "required": ["reply", "terminate"],
                "additionalProperties": False,
            },
            max_tokens=1024,
        )
        if correction and forecast.get("terminate"):
            value = 0.0
        else:
            future = hypothetical(public, action, forecast["reply"])
            posterior = beliefs(model, future, belief, config)
            (value, _, _), _ = best_action(model, future, posterior, config)
        cost = float(config.get("correction_cost", 0.05)) if correction and not forecast.get("terminate") else 0.0
        return {"hypothesis": hypothesis["text"], "forecast": forecast,
                "future_value": value, "cost": cost}

    parallel = min(len(belief), int(config.get("lookahead_workers", 1)))
    if parallel > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            branches = list(pool.map(evaluate, belief))
    else:
        branches = [evaluate(h) for h in belief]
    for hypothesis, branch in zip(belief, branches):
        total += hypothesis["weight"] * (branch["future_value"] - branch["cost"])
    return total, branches
