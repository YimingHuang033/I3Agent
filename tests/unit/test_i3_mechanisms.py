import itertools

import pytest

from methods.base import ContractError, Controller
from methods.i3 import FEATURES, OPTIONS, PartialMethod, FullMethod
from methods.i3.calibration import fit, threshold
from methods.i3.decision import discriminate, rank_questions, choose
from methods.i3.evidence import candidates, gate_archive, read_option, dialogue
from methods.i3.archive import partition


def test_all_compositions_and_mechanism_toggles():
    c = Controller(PartialMethod(None))
    for combination in itertools.product(*OPTIONS.values()):
        expected = dict(zip(OPTIONS, combination))
        assert c.rpc("configure", expected) == expected
    for code in FEATURES:
        c.rpc("configure", dict(disabled=[code]))
        checkpoint = c.checkpoint()
        c.rpc("configure", dict(disabled=[]))
        c.restore(checkpoint)
        assert c.method.enabled == FEATURES - {code}
    with pytest.raises(ContractError):
        Controller(FullMethod(None)).rpc("configure", {})
    with pytest.raises(ContractError):
        Controller(PartialMethod(None, {"fixed_run": True})).rpc("configure", {})


def test_a1_a2_fragment_price_and_verbatim():
    rows = [dict(id=str(i), role="user", content=t) for i,t in enumerate(
        ["Lunch order", "Office only until Friday", "I accept", "bus"])]
    packets, audit = candidates(rows, "Office", 3, {"retrieval":"targeted"}, FEATURES, None, {})
    assert packets[0]["sensitive"] and audit["scanned"] == 4
    assert rows[1] in packets[0]["rows"] and rows[2] in packets[0]["rows"]
    plan = {"read":[{"p":1,"value":.9}]}
    _, cost, net = read_option(None, {}, plan, packets[:1], {}, True)
    assert cost > .03 and net == [.9-cost]
    assert dialogue(rows)[1]["replies"][0] == "2"


def test_a3_proxy_not_reimported():
    class Gate:
        def json(self, *args, **kwargs):
            return dict(proxy_quote="", transfer=True, needs_history=True)

    def view(case, texts):
        return dict(context=dict(benchmark="pi"), native_ids=dict(case_id=case,user_id="u"),
                    history=[dict(id=str(i),role="user",content=t) for i,t in enumerate(texts)])
    msg = "On behalf of a colleague order red roses"
    v, old, state = partition(view("1",[msg]), {})
    assert not gate_archive(Gate(), v, old, state, {}, True)
    assert not state["gate"]["transfer"]
    v, old, pending = partition(view("2",[msg,"use my default"]),state)
    assert not gate_archive(Gate(),v,old,pending,state,True)


def branch(p, text):
    return dict(p=p,value=.5,action=dict(type="respond",text=text))


def question(text, answers, cost):
    return dict(text=text, answers=answers, understand=cost,answer=cost,correct=cost,
                posterior=[dict(p=1,value=.95)])


def test_c1_c2_c3_action_sets_and_question_cost():
    profile = fit([dict(user_id=str(i), correct_mass=.4) for i in range(10)])
    with pytest.raises(ContractError):
        threshold(profile,"0")
    with pytest.raises(ValueError):
        fit([dict(user_id="one", correct_mass=.8)]*40)
    config = dict(calibration=profile)
    view = dict(capabilities=["respond","ask"])
    branches = [branch(.5,"home"),branch(.5,"office")]
    qs = [question("Explain?",["yes","yes"],0),question("Where?",["a","b"],.01),
          question("Long form",["a","b"],.2)]
    assert rank_questions(qs,branches,config)[1]["text"] == "Where?"
    for cutoff, names, expected in [(.4,["home","office"],"ask"),(.9,["home","office"],"read"),
                                    (.9,["home","home"],"act")]:
        config["calibration"] = dict(profile,threshold=cutoff)
        plan = dict(ready=True, question="", questions=qs, query="place", read=[dict(p=1,value=.9)],
                    act=[branch(.5,t) for t in names])
        discriminate(plan, FEATURES, config, "out", view)
        assert choose(plan,"value",True,True,config)[0] == expected
