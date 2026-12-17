from methods.i3 import FEATURES
from methods.i3.revision import adjudicate


def fact(name, **overrides):
    item = dict(id=name, text=name, source_ids=["a"], scope="default", active=True,
                revision_of=[],depends_on=[],acceptance="standing",constraint="free",
                scene="",current_scene="",slot="",choice="",choice_ids=[],
                conditions=[],satisfied=[],commitment="",cancelled=False,completed=False)
    return {**item, **overrides}


def run(items, model=None):
    history = [dict(id=i,role="user") for i in "abc"]
    return adjudicate(dict(items=items),history,set(),FEATURES,model)


def test_b2_b3_b4_b5_b8():
    rep = run([fact("office"),fact("home",scene="weekend",current_scene="workday",
                                  acceptance="conditional",revision_of=["office"]),
               fact("unconfirmed",acceptance="unconfirmed"),fact("sold out",constraint="forced"),
               fact("error",constraint="failure"),fact("cancel",commitment="send",
                    conditions=["paid"],satisfied=["paid"],cancelled=True),
               fact("sent",completed=True,conditions=["paid"],satisfied=["paid"]),
               fact("waiting",conditions=["paid","ready"],satisfied=["paid"]),
               fact("send",conditions=["paid"],satisfied=["paid"])])
    assert {i["id"] for i in rep["items"] if i["active"]} == {"office","send"}


def test_b6_independent_choices_only():
    rep = run([fact("tea",scope="fact",slot="drink",choice="tea",source_ids=list("abc"),
                    choice_ids=list("aabc")),fact("coffee",constraint="forced",
                    slot="drink",choice="coffee",choice_ids=["a"])])
    assert rep["drift"][0]["streak"] == 3 and rep["drift"][0]["sustained"]


def test_b7_local_recomputation():
    class Model:
        def json(self, instruction, value, **kwargs):
            assert value["parameter"] == "route"
            return {"text":"new route","dependencies":["new"]}

    rep = run([fact("old"),fact("new",revision_of=["old"]),fact("unrelated"),
               fact("route",scope="fact",depends_on=["old"])], Model())
    assert rep["recomputed"] == ["route"]
    assert rep["items"][-1]["depends_on"] == ["new"]


def test_literal_scope_does_not_promote_assistant_proposals_or_questions():
    from methods.i3.revision import explicit_scope
    item = fact("r1", constraint="unknown")
    def classify(content, role="user"):
        return explicit_scope({"a": dict(role=role,content=content)}, item)
    assert classify("My default color is blue.") == "standing"
    assert classify("Only this time, choose green.") == "once"
    assert classify("我的默认饮品是茶。") == "standing"
    assert classify("My default color is blue?") is None
    assert classify("My default color is red.", "assistant") is None
    assert classify("My default color is red unless unavailable.") is None
