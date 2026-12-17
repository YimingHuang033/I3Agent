"""Split conformal action sets. Each held-out user contributes one worst-case score."""
import math
from ..base import ContractError


def fit(rows, alpha=.1):
    if not 0 < alpha < 1:
        raise ValueError("alpha outside (0,1)")
    users = {}
    for row in rows:
        uid = str(row["user_id"])
        p = row["correct_mass"]
        if row["user_id"] is None or not uid.strip() or type(p) not in (float, int) or not 0 <= p <= 1:
            raise ValueError("expected an identified user and correct action mass in [0,1]")
        users[uid] = min(p, users.get(uid, 1))
    k = math.ceil((len(users)+1)*(1-alpha))
    if k > len(users):
        raise ValueError("too few independent users for requested coverage")
    return dict(users=sorted(users), alpha=alpha, threshold=sorted(users.values(), reverse=True)[k-1])


def threshold(profile, owner):
    if not profile:
        return None
    if not owner or str(owner) in profile["users"]:
        raise ContractError("calibration/evaluation overlap or unidentified user")
    value = profile["threshold"]
    if not profile["users"] or not 0 <= value <= 1:
        raise ContractError("invalid calibration profile")
    return value
