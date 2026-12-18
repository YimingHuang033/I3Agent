"""Composable public-history policy for the four native workers."""
import copy
import json
import time

from ..base import ContractError, Method, validate_action
from ..policy import action_schema, fold, needs_intent, stop_hint, tool_requirements
from .archive import compact, partition
from .evidence import candidates, dialogue, extract_answer, gate_archive, read_option
from .decision import choose, discriminate
from .revision import RULES, adjudicate
from ..revoir import RevoirMethod
from ..voi import VoiMethod


FULL = dict(retrieval="targeted", revision="scoped", decision="value")
PARTIAL = dict(FULL, decision="scope")
V1_POLICIES = {"ours_full_scope": dict(FULL, decision="scope"), "ours_full_value": FULL.copy()}
FIXED = {"ours_full": FULL, **V1_POLICIES}
FEATURES = frozenset(f"{stage}{n}" for stage, count in (("A", 3), ("B", 8), ("C", 3))
                     for n in range(1, count+1))
OPTIONS = dict(retrieval=("stitch", "targeted", "recent", "all", "none"),
               revision=("stateforge", "scoped", "flat", "none"),
               decision=("voi", "revoir", "value", "scope", "ask_first", "direct"))


def resolve(method_id, overrides):
    if not isinstance(overrides, dict):
        raise ValueError("strategies must be an object")
    result = {**FIXED.get(method_id, PARTIAL), **overrides}
    for key, value in result.items():
        if value not in OPTIONS.get(key, ()):
            raise ValueError(f"invalid strategy {key}={value}, choices: {OPTIONS}")
    if method_id in FIXED and result != FIXED[method_id]:
        raise ValueError("use ours_partial to override the full policy")
    return result


SCOPE = """Check original speaker and explicit acceptance. Suggestions, silence, forced
choices and tool failures do not establish preferences. Preserve defaults under one-off
exceptions. Track context changes, expiry, supersession, dependencies and cancellations.
Check trigger, completion and alternatives before inferring drift from independent choices.
For items use scope exactly one of: default (explicit standing agreement), once
(one order only), context (condition or time window, active only if matched now),
withdrawal (explicit revocation), fact (observation only), unconfirmed (proposal).
Cite the user acceptance itself. Use revision_of for IDs replaced or temporarily
overridden. Keep underlying defaults active before applying exceptions. Archive IDs
precede the current request. Never apply an earlier order's one-off exception again."""

PLAN = """Propose the best non-question action. Never invent missing required parameters.
If blocked, propose a truthful non-executing response and set ready=false. If no further
evidence can be obtained, a safe explanation is a ready response. Respect native constraints.
For act give a distribution over plausible interpretations and utility of that SAME action
under each. For read and ask predict possible observations and best posterior action utility
after each observation. Use p summing to 1 per distribution and values in [0,1].
Return an empty query if the archive cannot help, otherwise targeted keywords for missing
slots, prior agreements or subsequent corrections. Only ask about the smallest distinction
that changes the action, allow other answers. Leave question empty when unnecessary.
Use original quotes for exceptions, dates and authorizations. Ignore inactive claims.
Report your best intent estimate. Do not treat forecasts as evidence.
Keep outcome labels concise (under 12 words) and avoid redundant branches; never repeat phrases; the whole JSON should stay under 1500 tokens."""


def features(method, disabled):
    if (not isinstance(disabled, list) or not all(isinstance(k, str) for k in disabled)
            or set(disabled) - FEATURES or (method in FIXED and disabled)):
        raise ValueError("disable only A1-A3, B1-B8 or C1-C3 in ours_partial")
    return FEATURES.difference(disabled)


def schema(view, enabled=FEATURES):
    string = {"type": "string"}
    label = {"type": "string", "maxLength": 200}
    number = {"type": "number", "minimum": 0, "maximum": 1}
    forecast = {"type": "array", "minItems": 1, "maxItems": 4, "items": {
        "type": "object", "properties": {"outcome": label, "p": number, "value": number},
        "required": ["outcome", "p", "value"], "additionalProperties": False}}
    candidate = action_schema(view, require_intent=False)
    candidate["required"] = ["type"]
    candidate["properties"].pop("diagnostics")
    if "tool" not in view["capabilities"]:
        candidate["properties"].pop("name")
        candidate["properties"].pop("arguments")
        if "wait" not in view["capabilities"]:
            candidate["required"].append("text")
    candidate["properties"]["type"]["enum"] = [c for c in view["capabilities"] if c != "ask"]
    props = dict(action=candidate, ready={"type": "boolean"}, query=string, question=string,
                 intent=string, act=forecast, read=forecast, ask=forecast)
    if enabled.intersection({"C1", "C2", "C3"}):
        props["act"] = copy.deepcopy(forecast)
        branch = props["act"]["items"]
        branch["properties"]["action"] = candidate
        branch["required"].append("action")
    if "C3" in enabled:
        question = dict(text={"type": "string", "maxLength": 500},
                        answers={"type": "array", "items": label, "maxItems": 4},
                        understand=number, answer=number, correct=number, posterior=forecast)
        props["questions"] = {"type": "array", "maxItems": 3, "items": {"type": "object",
                              "properties": question, "required": list(question),
                              "additionalProperties": False}}
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


class FullMethod(Method):
    method_id = "ours_full"

    def __init__(self, model, config=None, journal=None):
        super().__init__(model, config, journal)
        self.strategies = resolve(self.method_id, self.config.get("strategies", {}))
        self.enabled = features(self.method_id, self.config.get("disabled", []))

    def act(self, observation, repair=None):
        started = time.perf_counter()
        initial_tokens = getattr(self.model, "tokens", 0)
        view, archive, pending = partition(observation, self.state)
        if repair:
            view["repair"] = repair
        enabled = self.enabled
        archive = gate_archive(self.model, view, archive, pending, self.state, enabled)
        current = view["history"]
        view["memory_gate"] = pending["gate"]
        mode = self.strategies["retrieval"]
        revision = self.strategies["revision"]
        size = int(self.config.get("chunk_size", 4))
        limit = int(self.config.get("max_reads", 2))
        if size < 1 or limit < 0:
            raise ValueError("invalid retrieval budget")
        seen = set()
        trace = []
        can_ask = "ask" in view["capabilities"] and self.questions < self.config.get("max_questions", 2)
        for step in range(limit + 1):
            visible = [row for row in archive if row["id"] in seen]
            remaining = [row for row in archive if row["id"] not in seen]
            can_read = mode != "none" and bool(remaining) and step < limit
            view["history"] = compact(visible + current)
            view["archive_ids"] = [r["id"] for r in visible]
            view["can_read"], view["can_ask"] = can_read, can_ask
            view.pop("active_state", None)
            if "B1" in enabled:
                view["dialogue"] = dialogue(view["history"])
            if revision != "none":
                if revision == "scoped":
                    view["revision_rules"] = SCOPE + RULES
                    view["i3_evidence"] = True
                previous = {}
                if (revision == "stateforge" and self.state.get("owner") == pending["owner"]
                        and self.state.get("gate", {}).get("transfer") and visible):
                    previous = {"representation": self.state.get("representation", {})}
                view["active_state"] = fold(self.model, view, previous, applicability=revision == "scoped")
                if revision == "scoped":
                    adjudicate(view["active_state"], view["history"], set(view["archive_ids"]),
                               enabled, self.model)
            pin = view["context"].get("required_tool_choice")
            if (view["context"].get("benchmark") == "mempa" and isinstance(pin, dict)
                    and view["capabilities"] == ["tool"]):
                # This native retry fixes the action; only its payload is undecided.
                tool = view["tools"][0]["function"]
                if tool["name"] != pin["function"]["name"]:
                    raise ContractError("MemPA forced tool mismatch")
                params = copy.deepcopy(tool["parameters"])
                params.setdefault("additionalProperties", False)
                args = self.model.json(
                    "Fill the pinned tool's arguments using its exact schema and the current "
                    "public turn. Include supported evidence and application when offered. "
                    "For render tools write the actual requested content, not a promise or "
                    "a description of the tool. Do not invent facts or tool results.",
                    view, schema=params, max_tokens=2048)
                kind = "tool"
                scores = {}
                plan = {"action": {"type": "tool", "name": tool["name"], "arguments": args},
                        "intent": "native forced call"}
                trace.append(dict(choice=kind, pinned=tool["name"]))
                break
            if self.strategies["decision"] in ("voi", "revoir"):
                if can_read and not seen:
                    query = " ".join(str(row["content"]) for row in current)
                    packets, audit = candidates(remaining, query, size, self.strategies, enabled,
                                                self.model, self.config)
                    selected = [row["id"] for p in packets for row in p["rows"]]
                    seen.update(selected if mode == "all" else selected[:size])
                    trace.append(dict(choice="read", retrieval=audit))
                    continue
                cls = RevoirMethod if self.strategies["decision"] == "revoir" else VoiMethod
                head = cls(self.model, self.config, self.journal)
                head.state["questions"] = self.questions
                staged = dict(view, context=dict(view["context"], active_state=view.get("active_state", {})))
                action = head.act(staged, repair)
                scores = {}
                kind = action["type"]
                trace.append(dict(choice=kind, baseline=head.method_id))
                plan = {"action": action, "question": action.get("text", ""),
                        "intent": action.get("diagnostics", {}).get("intent", "")}
                break
            contract = schema(view, enabled)
            instructions = PLAN + """
For every act branch give the concrete optimal action under that interpretation,
but value scores the SAME top-level immediate action. Only use currently supported
parameters. Set ready=false when required facts are missing. If a rule is blocked,
cancelled, inactive or complete, do not use it. Drift is tentative, not consent.
When the user asks you to repeat an explicit value in the current request, set ready=true
and reply with that value alone, even for a proxy. No external action is required.
For divergent actions propose up to three minimal questions allowing other answers.
Each answers array predicts one answer label per act branch in matching order.
Estimate normalized incremental costs of understanding, answering and later correction.
Use [] when no clarification is needed. All posterior distributions sum to one.
"""
            if self.method_id == "ours_full_scope":
                instructions += ("Verify the original agreement, acceptance, scope and later changes. "
                                 "Read missing evidence first. Act on a unique valid resolution, "
                                 "otherwise ask only about the remaining conflict.")
            elif self.method_id == "ours_full_value":
                instructions += ("Evaluate acting now and the posterior value of each feasible "
                                 "read or question separately. Mark ready by feasibility alone.")
            if repair:
                bad = json.dumps(repair.get("bad_action"), ensure_ascii=False)[:300]
                instructions += ("\nA previous response was rejected by the action validator: "
                                 + str(repair.get("error"))
                                 + ". Correct that exact issue now. A respond or ask action requires "
                                 "non-empty useful text; never return an empty string. Rejected action: "
                                 + bad + "\n")
            plan = self.model.json(instructions + stop_hint(view) + tool_requirements(view), view,
                                   schema=contract, max_tokens=8192)
            if (not isinstance(plan, dict) or not set(contract["required"]) <= plan.keys()
                    or not isinstance(plan["ready"], bool)
                    or not all(isinstance(plan[k], str) for k in ("query", "question", "intent"))):
                raise ContractError("invalid decision fields")
            if (can_read and not seen and pending["gate"]["needs_history"]
                    and "A3" in enabled and self.strategies["decision"] != "direct"):
                if self.method_id != "ours_full_value":
                    plan["ready"] = False
                plan["query"] = plan["query"].strip() or " ".join(
                    str(row["content"]) for row in current if row["role"] == "user")
            effective = dict(self.config, policy_id=self.method_id)
            plan["explicit_actions"] = "C1" in enabled
            info = discriminate(plan, enabled, effective, pending["owner"][1], view)
            audit, selected = {}, []
            if can_read and plan["query"].strip() and not plan.get("consensus"):
                packets, audit = candidates(remaining, plan["query"], size, self.strategies,
                                            enabled, self.model, effective)
                if packets:
                    selected, effective["read_cost"], audit["net"] = read_option(
                        self.model, view, plan, packets, effective, "A1" in enabled and mode == "targeted")
                else:
                    can_read = False
            if not plan["ready"] and not ((can_ask and plan["question"].strip()) or
                                          (can_read and plan["query"].strip())):
                if "respond" not in view["capabilities"]:
                    raise ContractError("no legal response without missing parameters")
                quote = None
                if not effective.get("calibration") and not view.get("tools"):
                    quote = extract_answer(self.model, view)
                plan["action"] = {"type": "respond", "text": quote or "I lack enough verified information to proceed."}
                kind, scores = "act", {"abstained": not quote}
            else:
                kind, scores = choose(plan, self.strategies["decision"], can_read, can_ask, effective)
            trace.append(dict(choice=kind, scores=scores, sources=view["archive_ids"],
                              retrieval=audit, distribution=info, gate=pending["gate"]))
            if kind != "read":
                break
            batch = [r for packet in selected for r in packet["rows"]]
            if mode != "all":
                batch = batch[:size]
            audit["originals"] = [r["id"] for r in batch]
            audit["risk_rereads"] = [p["rows"][0]["id"] for p in selected
                                     if p["sensitive"] and p["rows"][0]["id"] in audit["originals"]]
            audit["read_bytes"] = sum(len(str(r["content"]).encode()) for r in batch)
            seen.update(audit["originals"])

        if kind == "ask":
            action = {"type": "ask", "text": plan["question"]}
        else:
            action = plan["action"]
            if not isinstance(action, dict) or action.get("type") == "ask":
                raise ContractError("expected non-question candidate")
        if (not self.config.get("calibration") and not pending["gate"]["personal"]
                and action.get("type") == "respond"
                and not scores.get("abstained") and any(
                    token in str(r["content"]).casefold() for r in current if r["role"] == "user"
                    for token in ("only", "verbatim", "只回答", "只回复", "只返回", "原文"))):
            quote = extract_answer(self.model, view)
            if quote:
                action["text"] = quote
        if "B8" in enabled and action.get("type") == "tool":
            # A tool that fulfils a tracked promise must be tied to a live commitment.
            tracked = [i for i in view.get("active_state", {}).get("items", []) if i.get("commitment")]
            promises = [i for i in tracked if i.get("active")]
            if promises:
                binding = self.model.json(
                    "Identify which listed live promise this exact tool invocation would fulfil. "
                    "Only live promises are listed; return an empty id for a distinct "
                    "independent request, a read-only check, or when no listed promise matches.",
                    {"action": action, "promises": promises, "current": current},
                    schema={"type":"object","properties":{"id":{"type":"string",
                            "enum":[""]+[i["id"] for i in promises]}},
                            "required":["id"],"additionalProperties":False},max_tokens=128)
                if binding["id"] and not any(i["id"] == binding["id"] and i["active"] for i in promises):
                    raise ContractError("commitment inactive, cancelled, completed or awaiting conditions")
        if repair and action.get("type") in {"respond", "ask"} and not str(action.get("text") or "").strip():
            # One repair attempt already asked the model for non-empty text. If it
            # still returns an empty turn, use the method's existing safe abstain
            # wording and record the guard instead of aborting the whole task.
            if action.get("type") == "respond" and "respond" in view["capabilities"]:
                action = {"type": "respond", "text": "I lack enough verified information to proceed."}
                trace.append({"choice": "safe_response", "empty_text_guard": True})
            elif "ask" in view["capabilities"]:
                action = {"type": "ask", "text": plan["question"].strip() or "Could you clarify what you would like me to do?"}
                trace.append({"choice": "ask", "empty_text_guard": True})
        if needs_intent(view):
            action["diagnostics"] = {"intent": plan["intent"]}
        validate_action(action, observation, require_intent=needs_intent(view))
        self.questions += int(kind == "ask")
        pending.update(strategies=self.strategies, last_decision=trace,
                       representation=view.get("active_state", {}), read_count=len(seen))
        self.state = pending
        if self.journal is not None:
            self.journal.add("planning", method=self.method_id, session=self.session_id,
                             strategies=self.strategies, decision=trace, read_count=len(seen),
                             disabled=sorted(FEATURES-enabled), seconds=time.perf_counter()-started,
                             tokens=getattr(self.model, "tokens", 0)-initial_tokens)
        return action


class ScopeMethod(FullMethod):
    """Notion candidate 1: resolve applicable agreements before asking."""
    method_id = "ours_full_scope"


class ValueMethod(FullMethod):
    """Notion candidate 2: compare immediate and net posterior utilities."""
    method_id = "ours_full_value"


class PartialMethod(FullMethod):
    method_id = "ours_partial"

    def configure(self, disabled=None, **changes):
        """Switch between turns in an interactive controller, retaining raw observations."""
        if self.config.get("fixed_run"):
            raise ContractError("formal runs use immutable strategies")
        selected = resolve(self.method_id, {**self.strategies, **changes})
        if disabled is not None:
            self.enabled = features(self.method_id, disabled)
        self.strategies = selected
        self.state.pop("representation", None)
        self.state["strategies"] = selected.copy()
        if self.journal is not None:
            self.journal.add("strategy_change", session=self.session_id, strategies=selected, disabled=sorted(FEATURES-self.enabled))
        return selected.copy()

    def snapshot(self):
        return {**super().snapshot(), "strategies": self.strategies.copy(),
                "disabled": sorted(FEATURES-self.enabled)}

    def restore(self, snapshot):
        selected = resolve(self.method_id, snapshot.get("strategies", self.strategies))
        restored = features(self.method_id, snapshot.get("disabled", []))
        if self.config.get("fixed_run") and (selected != self.strategies or restored != self.enabled):
            raise ContractError("strategy mismatch on formal restore")
        super().restore(snapshot)
        self.enabled = restored
        self.strategies = selected
