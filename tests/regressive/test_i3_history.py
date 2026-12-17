from methods.i3.archive import partition


def observation(user, case, messages):
    return dict(native_ids=dict(user_id=user, case_id=case), context={"benchmark": "pi"},
                history=[dict(id=str(i), role="user", content=x) for i, x in enumerate(messages)])


def test_reimport_only_originals_and_isolate_users():
    _, _, state = partition(observation("alice", "1", ["office", "home today only"]), {})
    state["representation"] = {"guess": "home forever"}
    view, archive, state = partition(observation("alice", "2", ["again"]), state)
    assert [r["content"] for r in archive] == ["office", "home today only"]
    assert not set(r["id"] for r in archive) & set(r["id"] for r in view["history"])
    assert "guess" not in str(state)
    _, archive, _ = partition(observation("bob", "3", ["again"]), state)
    assert not archive


def test_current_clarification_stays_visible():
    _, _, state = partition(observation("u", "1", ["old", "order"]), {})
    view, archive, _ = partition(observation("u", "1", ["old", "order", "today only"]), state)
    assert [r["content"] for r in view["history"]] == ["order", "today only"]
    assert [r["content"] for r in archive] == ["old"]


def test_exception_vs_new_default_on_reimport():
    from methods.i3.revision import revise

    history = [dict(id="a", role="user"), dict(id="b", role="user")]
    def after(scope, archived):
        items = [
            dict(id="office", active=True, scope="default", source_ids=["a"], revision_of=[]),
            dict(id="home", active=True, scope=scope, source_ids=["b"], revision_of=["office"]),
            dict(id="route", active=True, scope="fact", source_ids=["a"], revision_of=[],
                 depends_on=["office"]),
        ]
        result = revise({"items": items}, history, archived)
        return [item["id"] for item in result["items"] if item["active"]]

    assert after("once", {"a"}) == ["home"]
    assert after("once", {"a", "b"}) == ["office", "route"]
    assert after("default", {"a", "b"}) == ["home"]
    assert after("withdrawal", {"a", "b"}) == []
    history[1]["role"] = "assistant"
    assert after("default", {"a", "b"}) == ["office", "route"]


def test_infeasible_action_does_not_suppress_valuable_read():
    from methods.i3.decision import choose
    plan = dict(ready=False, act=[dict(p=1,value=.9)], read=[dict(p=1,value=.65)],
                ask=[dict(p=1,value=1)], question="Where?",query="address")
    assert choose(plan, "value", True, True, dict(read_cost=.031,question_cost=1.25))[0] == "read"
