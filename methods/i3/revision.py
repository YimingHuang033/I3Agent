"""Apply scoped supersession without promoting predictions to user facts."""
import re

from ..base import ContractError
from ..policy import prune_dependencies


def revise(representation, history, archive_ids):
    events = {row["id"]: row for row in history}
    items = representation["items"]
    active = []
    for item in items:
        scope = item.get("scope")
        sources = item["source_ids"]
        if scope not in ("default", "once", "context", "withdrawal", "fact", "unconfirmed"):
            raise ContractError("unknown scope, use the revision_rules vocabulary")
        if scope == "unconfirmed" or (scope == "once" and not any(
            i not in archive_ids and events[i]["role"] == "user" for i in sources
        )):
            item["active"] = False
        # A suggestion or a tool outcome alone cannot establish/change an agreement.
        if scope != "fact" and not any(events[i]["role"] == "user" for i in sources):
            item["active"] = False
        if item["active"]:
            active.append(item)
    # Permanent revisions retire predecessors. Exceptions shadow them for this turn only.
    retired = {key for row in active if row["scope"] in ("default", "withdrawal")
               for key in row.get("revision_of", [])}
    shadowed = {key for row in active if row["scope"] in ("once", "context")
                and row["id"] not in retired for key in row.get("revision_of", [])}
    for item in items:
        if item["id"] in retired | shadowed or item["scope"] == "withdrawal":
            item["active"] = False
    representation["items"] = prune_dependencies(items)
    representation["retired"] = sorted(retired)
    representation["shadowed"] = sorted(shadowed)
    return representation


def evidence_schema():
    strings = {"type": "array", "items": {"type": "string"}}
    return {
        "acceptance": {"type": "string", "enum": [
            "standing", "once", "conditional", "withdrawn", "unconfirmed", "fact"]},
        "constraint": {"type": "string", "enum": [
            "free", "forced", "failure", "proxy", "unknown"]},
        "scene": {"type": "string"}, "current_scene": {"type": "string"},
        "slot": {"type": "string"}, "choice": {"type": "string"},
        "choice_ids": strings, "conditions": strings, "satisfied": strings,
        "commitment": {"type": "string"}, "cancelled": {"type": "boolean"},
        "completed": {"type": "boolean"},
    }


RULES = """Use unique item ids such as r1, r2. Each dependency and revision must refer
to another item in this output. For each item classify acceptance, constraints and current scene explicitly.
Use empty strings/lists or false for absent fields. For a free observable choice, provide
slot, choice and independent user choice_ids (subset of source_ids). Never count a
repeated report as a new choice. Record a conditional commitment as the promised
action, required conditions, satisfied subset and whether cancelled or already completed.
Use matching scene names for applicable rules, empty scene for global rules. Mark
instructions from earlier cases as archived. Never infer acceptance from silence."""


def explicit_scope(events, item):
    """Recognise only unambiguous, single-speaker declarations of scope.

    Scope is evidence about a quoted assertion, never authority to use a tool.
    Ambiguous, negative and conditional statements still require semantic review.
    """
    if len(item["source_ids"]) != 1 or item["constraint"] not in ("unknown", "free"):
        return None
    row = events[item["source_ids"][0]]
    if row["role"] != "user":
        return None
    raw = str(row.get("content", "")).strip()
    if re.search(r'[?？"“”「」]|\b(?:not|never|unless|if|except|maybe|cancel|no longer)\b|不|撤销|取消|假如|如果|除非', raw, re.I):
        return None
    once = re.match(r"^(?:(?:only|just) (?:this (?:time|once)|for this [a-z]+)|仅限本次|仅这次|只限这次|这一次|只这一次)[,，、 ]*",raw,re.I)
    if once and len(raw[once.end():].strip()) > 1:
        return "once"
    if re.fullmatch(r"(?:my default [^.!;。；]+? is |(?:set|change) my default [^.!;。；]+? to |"
                    r"(?:我的)?默认[^。；]+?(?:为|是|设为|改为)|以后(?:都|一律))[^.!;。；]+[.!。]?",raw,re.I):
        return "standing"
    return None


def adjudicate(rep, history, archived, enabled, model):
    events = {r["id"]: r for r in history}
    items = rep["items"]
    counts = {}
    blocked = set()
    for item in items:
        sources = set(item["source_ids"])
        users = {i for i in sources if events[i]["role"] == "user"}
        if item["commitment"].strip().casefold() in {"none", "null", "n/a", "无"}:
            item["commitment"] = ""
        literal = explicit_scope(events, item) if "B2" in enabled else None
        if literal and not item["conditions"] and not (item["completed"] or item["cancelled"]):
            item.update(acceptance=literal, scope="once" if literal == "once" else "default",
                        active=True, constraint="free", literal_scope=True,
                        text=events[item["source_ids"][0]]["content"])
        free = item["constraint"] == "free"
        if "B2" in enabled and item["scope"] != "fact":
            item["scope"] = {"standing": "default", "once": "once", "conditional": "context",
                             "withdrawn": "withdrawal"}.get(item["acceptance"], "unconfirmed")
        if "B4" in enabled and item["scene"] and item["scene"] != item["current_scene"]:
            blocked.add(item["id"])
        if "B5" in enabled and not free and item["scope"] != "fact":
            blocked.add(item["id"])
        if "B8" in enabled and (item["commitment"] or item["conditions"]):
            if (item["cancelled"] or item["completed"] or (not item["conditions"] and not literal)
                    or not set(item["conditions"]) <= set(item["satisfied"])):
                blocked.add(item["id"])
        if item["id"] in blocked:
            item["active"] = False
        if "B6" in enabled and free and item["slot"] and item["choice"] and item["active"]:
            key = (item["slot"], item["scene"])
            for event in users.intersection(item["choice_ids"]):
                counts.setdefault(key, {})[event] = item["choice"]
    drift = []
    for (slot, scene), observations in counts.items():
        ordered = [observations[i] for i in events if i in observations]
        if not ordered:
            continue
        latest = ordered[-1]
        streak = 0
        for choice in reversed(ordered):
            if choice != latest:
                break
            streak += 1
        drift.append(dict(slot=slot, scene=scene, choice=latest, streak=streak,
                          support=(1+streak)/(2+streak), sustained=streak >= 3,
                          alternative="occasional exception", sources=list(observations)))
    rep["drift"] = drift
    rep["blocked"] = sorted(blocked)
    if "B3" not in enabled:
        for item in items:
            item["revision_of"] = []
    if "B7" not in enabled:
        for item in items:
            item["depends_on"] = []
    before = {r["id"] for r in items if r["active"]}
    revise(rep, history, archived)
    lost = [r for r in rep["items"] if r["id"] in before and not r["active"]
            and r["depends_on"] and r["id"] not in rep["retired"] + rep["shadowed"]
            and r["scope"] == "fact"]
    rep["recomputed"] = []
    if not lost:
        return rep
    # Only derived facts can be repaired. A replacement needs independent live premises.
    active = {r["id"]: r for r in rep["items"] if r["active"]}
    for row in lost:
        if not active:
            break
        result = model.json(
            "Recompute only this derived parameter from the live premises. Return empty "
            "text and dependencies if unsupported. Do not create agreements.",
            {"parameter": row["text"], "live": list(active.values())},
            schema={"type": "object", "properties": {"text": {"type": "string"},
                    "dependencies": {"type": "array", "items": {"type": "string",
                    "enum": list(active)}}}, "required": ["text", "dependencies"],
                    "additionalProperties": False}, max_tokens=256)
        deps = set(result["dependencies"])
        if deps and deps <= active.keys() and result["text"].strip():
            sources = sorted({i for d in deps for i in active[d]["source_ids"]})
            row.update(text=result["text"], depends_on=sorted(deps), source_ids=sources, active=True)
            active[row["id"]] = row
            rep["recomputed"].append(row["id"])
    return rep
