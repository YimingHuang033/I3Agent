"""One-step estimates are model predictions, never observations."""
import math

from ..base import ContractError


def estimate(branches):
    if not isinstance(branches, list) or not branches:
        raise ContractError("expected nonempty forecast")
    total = value = 0.0
    for row in branches:
        if not isinstance(row, dict):
            raise ContractError("invalid branch")
        p, v = row.get("p"), row.get("value")
        if any(type(x) not in (int, float) or not 0 <= x <= 1 for x in (p, v)):
            raise ContractError("invalid probability or value")
        total += p
        value += p * v
    # One-step model forecasts often miss exact unit mass by rounding (for example
    # thirds summing to 0.99). Accept a small deviation and renormalise; larger
    # errors remain contract violations that go through the single repair attempt.
    if len(branches) == 1:
        # A single predicted outcome carries all relative mass; any positive p in
        # [0,1] normalises to value 1 for that branch without changing its utility.
        if total <= 0:
            raise ContractError("invalid probability or value")
        return value / total
    if not math.isclose(total, 1, abs_tol=0.05):
        raise ContractError("forecast mass must sum to one")
    return value / total


def choose(plan, mode, can_read, can_ask, config):
    immediate = estimate(plan["act"])
    scores = {"act": immediate}
    if plan.get("consensus") and plan["ready"]:
        return "act", scores
    if not plan.get("explicit_actions") and plan["ready"] and all(b["value"] >= config.get("acceptable_threshold", 0.8)
                             for b in plan["act"] if b["p"]):
        return "act", scores
    for kind, available, cost in (
        ("read", can_read and plan["query"].strip(), config.get("read_cost", 0.03)),
        ("ask", can_ask and plan["question"].strip(), config.get("question_cost", 0.1)),
    ):
        if available:
            scores[kind] = estimate(plan[kind]) - cost
    # A missing parameter makes the immediate proposal infeasible. Its predicted
    # utility is not a stopping bound; compare only available information sources.
    options = [k for k in scores if k != "act" or plan["ready"]]
    if not options:
        raise ContractError("missing parameters and no legal evidence source, propose a safe response")
    if config.get("policy_id") not in ("ours_full_scope", "ours_full_value") and plan.get("prefer") in options:
        return plan["prefer"], scores
    if mode in ("scope", "ask_first"):
        order = ("read", "ask", "act") if mode == "scope" else ("ask", "read", "act")
        return next(k for k in order if k in options), scores
    if mode == "direct" and plan["ready"]:
        return "act", scores
    return max(options, key=scores.get), scores


def action_key(action):
    import json
    kind = action["type"]
    payload = (action.get("name"), action.get("arguments")) if kind == "tool" else action.get("text", "").strip()
    return json.dumps([kind, payload], sort_keys=True, ensure_ascii=False)


def entropy(weights):
    return -sum(p*math.log2(p) for p in weights if p > 0)


def rank_questions(questions, branches, config):
    """A predicted answer partitions the interpretations; score information about actions."""
    from collections import defaultdict
    best = None
    for question in questions:
        labels = question["answers"]
        if not question["text"].strip() or len(labels) != len(branches):
            continue
        joint = defaultdict(lambda: defaultdict(float))
        marginal = defaultdict(float)
        for branch, answer in zip(branches, labels):
            key = action_key(branch["action"])
            joint[answer][key] += branch["p"]
            marginal[key] += branch["p"]
        gain = entropy(marginal.values())
        for group in joint.values():
            mass = sum(group.values())
            if mass:
                gain -= mass*entropy(p/mass for p in group.values())
        costs = [question[k] for k in ("understand", "answer", "correct")]
        if not all(type(c) in (int, float) and 0 <= c <= 1 for c in costs):
            raise ContractError("invalid question costs")
        cost = config.get("question_cost", .1) + sum(costs)
        score = gain/max(cost, 1e-9)
        key = (score, estimate(question["posterior"])-cost, -len(question["text"]))
        if best is None or key > best[0]:
            best = (key, question, cost)
    return best


def discriminate(plan, enabled, config, uid, view):
    from ..base import validate_action
    from .calibration import threshold
    estimate(plan["act"])
    masses, actions, dropped = {}, {}, []
    branches = plan["act"]
    if not enabled.intersection({"C1", "C2", "C3"}):
        for b in branches:
            b["action"] = plan["action"]
    for b in branches:
        if b["p"] <= 0:
            continue
        candidate = b["action"]
        if isinstance(candidate, dict) and candidate.get("type") == "ask":
            raise ContractError("question cannot be an action hypothesis")
        if plan["ready"]:
            checked = candidate
            if isinstance(candidate, dict) and candidate.get("type") in {"respond", "ask"}                     and not str(candidate.get("text") or "").strip():
                checked = dict(candidate, text="(branch)")
            try:
                validate_action(checked, view, require_intent=False)
            except ContractError as error:
                # Hypothetical interpretation branches need not all be legal.
                # Keep the legal mass, record the dropped branch, and let the
                # final submitted action keep its strict validation and repair.
                dropped.append({"error": str(error), "action": candidate})
                continue
        key = action_key(candidate)
        masses[key] = masses.get(key, 0.0) + b["p"]
        actions[key] = candidate
    if not masses:
        raise ContractError("no valid action hypotheses after branch validation")
    cutoff = threshold(config.get("calibration"), uid) if "C2" in enabled else None
    options = [key for key, mass in masses.items() if cutoff is None or mass >= cutoff]
    info = dict(masses=masses, candidates=options, threshold=cutoff, dropped=dropped)
    if "C3" in enabled:
        best = rank_questions(plan["questions"], branches, config)
        if best:
            rank, q, cost = best
            plan.update(question=q["text"], ask=q["posterior"])
            config["question_cost"] = cost
            info.update(question_score=rank[0], question_cost=cost)
    if "C1" in enabled and plan["ready"] and len(options) == 1:
        plan["action"] = actions[options[0]]
        plan["consensus"] = True
    if cutoff is not None:
        if len(options) != 1:
            # In value mode a nonempty ambiguous set still permits a supported
            # actionable candidate. Do not force a question over a higher-value read.
            if (config.get("policy_id") != "ours_full_value" or not options
                    or not plan["ready"] or action_key(plan["action"]) not in options):
                plan["ready"] = False
            plan["prefer"] = "ask" if options else "read"
            if not plan["question"].strip():
                plan["question"] = "请确认这次希望我怎么做，也可以补充其他选择。"
                plan["ask"] = [{"p": 1, "value": 0, "outcome": "unknown"}]
            if not options and not plan["query"].strip():
                plan["query"] = plan["intent"]
        elif plan["ready"]:
            plan["action"] = actions[options[0]]
            plan["consensus"] = True
    return info
