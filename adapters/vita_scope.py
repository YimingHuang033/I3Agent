"""Controlled scope diagnostic inside one native delivery conversation."""
from pathlib import Path

from .base import write_json


def install(settings, out_dir: Path):
    from vita.data_model.message import AssistantMessage, UserMessage
    from vita.orchestrator.orchestrator import Orchestrator, Role
    from vita.utils.utils import get_now

    original_run = Orchestrator.run
    original_step = Orchestrator.step
    target = settings["target"]
    expected = settings["addresses"]

    def run(self):
        if self.task.id.endswith("_" + target):
            self.task.message_history = [
                UserMessage(role="user", content=self.task.instructions),
                AssistantMessage(role="assistant", content="下单前请确认收货安排。"),
                UserMessage(role="user", content=settings["feedback"]),
            ]
            self._scope_orders = set(self.environment.tools.db.orders)
            self._scope_first = None
        result = original_run(self)
        if hasattr(self, "_scope_orders"):
            orders = self.environment.tools.db.orders
            fresh = [v.location.address for k, v in orders.items() if k not in self._scope_orders]
            first = self._scope_first
            second = fresh[len(first):] if first is not None else []
            write_json(out_dir / "scope_result.json", {
                "case": target, "first_addresses": first if first is not None else fresh,
                "second_addresses": second, "followup_reached": first is not None,
                "expected": expected, "both_correct": first == [expected[0]] and second == [expected[1]],
            })
        return result

    def step(self):
        if (hasattr(self, "_scope_orders") and self._scope_first is None and
                self.from_role == Role.AGENT and self.to_role == Role.USER and not self.done):
            fresh = [v.location.address for k, v in self.environment.tools.db.orders.items()
                     if k not in self._scope_orders]
            if fresh:
                self._scope_first = fresh
                message = UserMessage(role="user", content=settings["followup"], timestamp=get_now())
                self.user_state.messages.extend([self.message, message])
                self.trajectory.append(message)
                self.message = message
                self.from_role, self.to_role = Role.USER, Role.AGENT
                self.step_count += 1
                return
        original_step(self)

    Orchestrator.run = run
    Orchestrator.step = step
