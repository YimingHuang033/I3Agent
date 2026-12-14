import copy

import pytest

from methods.base import ContractError
from methods.policy import fold, prune_dependencies


def representation():
    return {
        "items": [
            {"id": "premise", "text": "old preference", "active": False, "source_ids": ["e1"], "scope": "default", "revision_of": [], "depends_on": []},
            {"id": "derived", "text": "derived choice", "active": True, "source_ids": ["e1"], "scope": "default", "revision_of": [], "depends_on": ["premise"]},
        ],
        "interpretations": [],
    }


class Responses:
    def __init__(self, values):
        self.values = iter(values)
        self.requests = []

    def json(self, instruction, value, **kwargs):
        self.requests.append((value, kwargs))
        return copy.deepcopy(next(self.values))


def test_nested_dependencies_repair_without_changing_revocation():
    good = representation()
    bad = copy.deepcopy(good)
    bad["items"][1]["depends_on"] = [{"id": "premise"}]
    model = Responses([bad, good])
    result = fold(model, {"history": [{"id": "e1"}]}, {})
    assert len(model.requests) == 2
    schema = model.requests[0][1]["schema"]
    assert schema["properties"]["items"]["items"]["properties"]["depends_on"]["items"]["type"] == "string"
    assert result["items"][1]["active"] is False
    assert good["items"][1]["active"] is True
    assert bad["items"][1]["depends_on"] == [{"id": "premise"}]


def test_repeated_bad_relationships_fail_with_contract_error():
    bad = representation()
    bad["items"][1]["depends_on"] = [{"id": "premise"}]
    with pytest.raises(ContractError, match="after one repair"):
        fold(Responses([bad, bad]), {"history": [{"id": "e1"}]}, {})
    with pytest.raises(ContractError, match="item ID strings"):
        prune_dependencies(bad["items"])


def test_nested_source_ids_trigger_grounding_repair():
    bad = representation()
    bad["items"][0]["source_ids"] = [{"id": "e1"}]
    model = Responses([bad, representation()])
    result = fold(model, {"history": [{"id": "e1"}]}, {})
    assert len(model.requests) == 2
    assert result["items"][0]["source_ids"] == ["e1"]
