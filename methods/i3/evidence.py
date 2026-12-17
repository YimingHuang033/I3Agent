"""Evidence selection and selective transfer across native cases."""
import hashlib
import re
import time

from ..base import ContractError
from ..stitch import StitchMethod
from .archive import retrieve, terms

RISK = re.compile(r"\d|不|否|仅|只|限|除|禁止|许可|别|改|取消|周|月|明天|今天|以后|默认|"
                  r"\b(no|not|never|only|unless|except|until|before|after|instead|always|"
                  r"permission|allow|cancel|today|tomorrow|week|may|must)\b|n't", re.I)


def fingerprint(row):
    return hashlib.sha256(str((row["role"], row["content"])).encode()).hexdigest()


def neighbours(rows, i):
    # Case-prefixed ids come from partition(). Never bridge two native cases.
    prefix = rows[i]["id"].rpartition(":")[0]
    return [j for j in (i, i+1, i-1, i+2) if 0 <= j < len(rows)
            and rows[j]["id"].rpartition(":")[0] == prefix]


def dialogue(rows):
    return [{"source": row["id"], "speaker": row["role"],
             "replies": [rows[j]["id"] for j in neighbours(rows, i) if j > i]}
            for i, row in enumerate(rows)]


def permission(model, view):
    keys = ("needs_history", "transfer")
    props = {k: {"type": "boolean"} for k in keys}
    props["proxy_quote"] = {"type": "string"}
    result = model.json(
        "Classify only the user's request. needs_history=true when an earlier agreement "
        "is needed (my default, repeat, usual). transfer=true only for reusable personal "
        "information. For an explicit proxy request quote exactly the phrase identifying "
        "the other beneficiary. For self requests like my default return proxy_quote empty. "
        "No proxy evidence means an empty string. Do not infer third parties.",
        view, schema={"type": "object", "properties": props,
                      "required": list(props), "additionalProperties": False}, max_tokens=256)
    if any(type(result.get(k)) is not bool for k in keys) or not isinstance(result.get("proxy_quote"), str):
        raise ContractError("invalid memory permission")
    source = " ".join(str(r["content"]) for r in view["history"] if r["role"] == "user")
    quote = result["proxy_quote"].strip()
    proxy = re.search(r"on behalf of|for (?:my |a |the )?(?:friend|coworker|colleague)|"
                      r"(?:替|帮|给)(?:朋友|同事|别人|他人)", source, re.I)
    if quote and quote not in source:
        quote = ""
    result["personal"] = not (proxy or quote)
    result["proxy_quote"] = proxy.group() if proxy else quote
    result["transfer"] &= result["personal"]
    if re.search(r"\b(my default|my usual|as before|same as last time)\b|照旧|老地方|再来一单|我的默认", source, re.I):
        result["needs_history"] = True
    result["needs_history"] &= result["personal"]
    return result


def gate_archive(model, view, archive, pending, state, enabled):
    same = state.get("owner") == pending["owner"]
    blocked = set(state.get("excluded", [])) if same else set()
    gate = permission(model, view) if enabled else dict(needs_history=True, personal=True, transfer=True)
    if not gate["personal"] or not gate["transfer"]:
        blocked.update(fingerprint(r) for r in pending["rows"][pending["start"]:])
    pending["excluded"] = sorted(blocked)
    pending["gate"] = gate
    pending["prior"] = [r for r in pending["prior"] if fingerprint(r) not in blocked]
    if not gate["needs_history"] or not gate["personal"]:
        return []
    return [r for r in archive if fingerprint(r) not in blocked]


def candidates(rows, query, size, modes, enabled, model, config):
    start = time.perf_counter()
    mode = modes["retrieval"]
    # Extractive summaries are locators only. Actions and state always cite originals.
    wanted = terms(query)

    def locator(row):
        raw = str(row["content"])
        sentences = re.split(r"(?<=[。！？.!?])\s*", raw)
        excerpt = max(sentences, key=lambda t: len(terms(t) & wanted))
        return dict(row, content=excerpt[:120])
    summaries = [locator(r) for r in rows]
    index = summaries if "A2" in enabled else rows
    if mode == "stitch":
        method = StitchMethod(model, dict(config, retrieval_top_k=size+1))
        found, _ = method.retrieve({"history": rows + [
            {"role": "user", "id": "__query__", "content": query}]}, {})
        ranked = [n["original"] for n in found["retrieved_memories"]
                  if n["original"]["id"] != "__query__"][:size]
    elif mode in ("recent", "all"):
        ranked = rows if mode == "all" else rows[-size:]
    else:
        ranked = retrieve(index, query, min(len(rows), 3*size), adjacent=False)
    positions = {r["id"]: i for i, r in enumerate(rows)}
    packets = []
    used = set()
    for hit in ranked:
        i = positions[hit["id"]]
        if i in used:
            continue
        sensitive = "A2" in enabled and bool(RISK.search(str(rows[i]["content"])))
        span = neighbours(rows, i) if sensitive or "B1" in enabled else [i]
        if mode in ("recent", "stitch"):
            span = [i]
        ids = [j for j in span if j not in used][:size]
        used.update(ids)
        packet = [rows[j] for j in ids]
        packets.append(dict(rows=packet, summary=summaries[i]["content"],
                            sensitive=sensitive, bytes=sum(len(str(r["content"]).encode()) for r in packet)))
        if len(packets) == 3 and mode == "targeted":
            break
    elapsed = time.perf_counter()-start
    for packet in packets:
        packet["cost"] = (config.get("read_cost", .03)
                          + config.get("byte_cost", .00001)*packet["bytes"]
                          + config.get("second_cost", .001)*elapsed)
    return packets, dict(scanned=len(rows), seconds=elapsed,
                         scanned_bytes=sum(len(str(r["content"]).encode()) for r in rows))


def read_option(model, view, plan, packets, config, price):
    from .decision import estimate
    if not packets:
        raise ContractError("retrieval returned no evidence")
    if not price:
        return packets, config.get("read_cost", .03), []
    # Reuse the read forecast for a single candidate. Estimate competing fragments separately.
    values = [estimate(plan["read"])]
    if len(packets) > 1:
        forecasts = model.json(
            "Predict best post-read action utility for each locator in input order. "
            "These summaries are forecasts only. Never treat them as observed facts.",
            {"current": view, "query": plan["query"], "locators": [p["summary"] for p in packets]},
            schema={"type": "object", "properties": {"values": {
                "type": "array", "items": {"type": "number", "minimum": 0, "maximum": 1},
                "minItems": len(packets), "maxItems": len(packets)}},
                "required": ["values"], "additionalProperties": False}, max_tokens=128)
        values = forecasts["values"]
    if len(values) != len(packets) or not all(type(v) in (int, float) and 0 <= v <= 1 for v in values):
        raise ContractError("invalid fragment values")
    net = [v-p["cost"] for v, p in zip(values, packets)]
    best = max(range(len(net)), key=net.__getitem__)
    plan["read"] = [{"p": 1, "value": values[best], "outcome": "fragment"}]
    return [packets[best]], packets[best]["cost"], net


def extract_answer(model, view):
    """Last-resort extractive reply. Never manufacture tool completion or a new fact."""
    history = view["history"]
    sources = {r["id"]: str(r["content"]) for r in history if r["role"] == "user"}
    if not sources:
        return None
    result = model.json(
        "The user may be asking for one already stated value. If so extract the shortest "
        "exact text span answering the current request, without adjacent time, other fields "
        "or a preposition. Cite the user message containing that span. An earlier one-time "
        "exception cannot change a standing agreement. A later permanent change replaces it. "
        "If this requires execution, guessing, or an unresolved conflict return empty quote. "
        "Never extract a tool instruction as a response.",
        {"messages": history, "archived": view["archive_ids"]},
        schema={"type":"object", "properties":{
            "source":{"type":"string","enum":list(sources)},
            "quote":{"type":"string"}}, "required":["source","quote"],
            "additionalProperties":False}, max_tokens=192)
    source = result["source"]
    quote = result["quote"].strip()
    if not quote or quote not in sources.get(source, ""):
        return None
    if source in view["archive_ids"]:
        records = [item for item in view.get("active_state", {}).get("items", [])
                   if source in item["source_ids"]]
        if not any(i["active"] and i["scope"] in ("context", "default", "fact") for i in records):
            return None
    return quote
