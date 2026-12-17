"""Direct and composed baselines with the same public worker contract."""
from .base import Method, public_view
from .policy import ACTION_SCHEMA, action_schema, fold, stop_hint, tool_requirements
from .revoir import RevoirMethod


class DirectMethod(Method):
    method_id = "direct"

    def act(self, observation, repair=None):
        view = public_view(observation)
        if repair:
            view["repair"] = repair
        return self.model.json("Choose the next action directly from the public conversation. "
                               + ACTION_SCHEMA + stop_hint(view) + tool_requirements(view),
                               view, schema=action_schema(view), max_tokens=2048)


class StateForgeRevoirMethod(RevoirMethod):
    method_id = "stateforge_revoir"

    def act(self, observation, repair=None):
        public = public_view(observation)
        owner = public["native_ids"].get("user_id")
        if owner != self.state.get("owner"):
            self.state = {"owner": owner}
        rep = fold(self.model, public, self.state, applicability=False)
        staged = dict(public, context=dict(public["context"], active_state=rep))
        result = super().act(staged, repair)
        self.state["representation"] = rep
        return result
