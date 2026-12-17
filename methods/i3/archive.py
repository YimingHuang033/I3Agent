"""Session-local public evidence. Never pass the index or unselected rows to the actor."""
import re
from collections import Counter

from ..base import public_view, strip_hidden_fields


def partition(observation, state):
    view = public_view(observation)
    view["context"] = strip_hidden_fields(view["context"])
    view["context"].pop("native_messages", None)
    ids = view["native_ids"]
    owner = [view["context"].get("benchmark"), ids.get("user_id")]
    same = owner == state.get("owner")
    case = ids.get("case_id")
    rows = strip_hidden_fields(view.pop("history"))
    archive = []
    if same and case == state.get("case"):
        archive = state["prior"]
        start = state["start"]
        if rows[:start] != state["rows"][:start]:
            start = 0  # native history was truncated
    else:
        if same and owner[1]:
            archive = state["prior"] + [
                dict(row, id=f"{state['serial']}:{row['id']}")
                for row in state["rows"] if row["role"] != "system"
            ]
        start = max((i for i, row in enumerate(rows) if row["role"] == "user"), default=0)
    next_state = dict(owner=owner, case=case, prior=archive, rows=rows, start=start,
                      serial=state.get("serial", 0) + 1)
    view["history"] = compact([r for r in rows[:start] if r["role"] == "system"]
                              + rows[start:])
    return view, archive + [r for r in rows[:start] if r["role"] != "system"], next_state


ROW_CHARS = 5000
HISTORY_CHARS = 32000


def compact(rows, row_chars=ROW_CHARS, history_chars=HISTORY_CHARS):
    """Bound the actor input while preserving the latest user request and recent rows."""
    shaped = []
    for row in rows:
        copy_row = dict(row)
        text = str(copy_row.get("content", ""))
        if len(text) > row_chars:
            head = row_chars * 2 // 3
            tail = row_chars - head - 32
            copy_row["content"] = text[:head] + " ... [older content omitted] ... " + text[-tail:]
            copy_row["content_truncated"] = True
        shaped.append(copy_row)
    systems = [r for r in shaped if r.get("role") == "system"]
    turns = [r for r in shaped if r.get("role") != "system"]
    users = [i for i, r in enumerate(turns) if r.get("role") == "user"]
    if not turns or sum(len(str(r.get("content", ""))) for r in shaped) <= history_chars:
        return shaped
    keep = set()
    anchor = users[-1] if users else len(turns) - 1
    keep.add(anchor)
    total = sum(len(str(r.get("content", ""))) for r in systems) + len(str(turns[anchor].get("content", "")))
    for i in range(len(turns) - 1, -1, -1):
        if i == anchor:
            continue
        size = len(str(turns[i].get("content", "")))
        if total + size > history_chars:
            continue
        keep.add(i)
        total += size
    kept = [r for r in systems] + [r for i, r in enumerate(turns) if i in keep]
    return kept


def terms(text):
    text = str(text).casefold()
    return set(re.findall(r"[a-z0-9]+|[一-鿿]", text))


def retrieve(rows, query, count, *, adjacent=True):
    """Prefer rare matching terms and recent corrections. Include adjacent responses."""
    tokens = [terms(r["content"]) for r in rows]
    freq = Counter(t for group in tokens for t in group)
    wanted = terms(query)

    def rank(i):
        return sum(1 / freq[t] for t in sorted(tokens[i] & wanted)), i

    if not adjacent:
        return [rows[i] for i in sorted(range(len(rows)), key=rank, reverse=True)[:count]]
    chosen = set()
    for i in sorted(range(len(rows)), key=rank, reverse=True):
        for j in (i, i + 1, i - 1):
            if 0 <= j < len(rows):
                chosen.add(j)
            if len(chosen) >= count:
                return [rows[j] for j in sorted(chosen)]
    return list(rows)
