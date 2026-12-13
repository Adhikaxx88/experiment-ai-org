"""Compile a case-specific plan returned by a protected Broker model action."""
import http.client
import json
from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from worker.orchestrator.task_plan import Agent, Assignment, Plan, assign


class PlanningState(TypedDict, total=False):
    run_id: str
    agents: list[dict]
    model_output: str
    assignments: list[dict]


class PlanningBlocked(RuntimeError):
    """Caller must handle policy, approval, quota or indeterminate outcomes."""


def submit_model_action(address: str, headers: dict[str, str], action: dict) -> str:
    connection = http.client.HTTPConnection(address, timeout=75)
    try:
        connection.request("POST", "/internal/v1/actions", json.dumps(action).encode(),
                           {**headers, "Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read(262145)
        if len(raw) > 262144:
            raise PlanningBlocked("model response exceeds planning limit")
        if response.status != 200:
            raise PlanningBlocked(f"broker returned HTTP {response.status}")
        result = json.loads(raw)
        if result.get("state") != "COMPLETED" or not result.get("receipt_id"):
            raise PlanningBlocked("planning action has no confirmed receipt")
        output = result.get("output")
        if not isinstance(output, str) or not output.strip():
            raise PlanningBlocked("planning output unavailable; reconcile action")
        return output
    finally:
        connection.close()


def compile_planner(model_action):
    """model_action is a bound Broker action for this run's approved goal input."""
    def propose(state: PlanningState):
        return {"model_output": model_action(UUID(state["run_id"]))}

    def validate(state: PlanningState):
        plan = Plan.model_validate_json(state["model_output"])
        agents = tuple(Agent.model_validate(agent) for agent in state["agents"])
        assignments: tuple[Assignment, ...] = assign(UUID(state["run_id"]), plan, agents)
        return {"assignments": [item.model_dump(mode="json") for item in assignments]}

    graph = StateGraph(PlanningState)
    graph.add_node("propose", propose)
    graph.add_node("validate", validate)
    graph.add_edge(START, "propose")
    graph.add_edge("propose", "validate")
    graph.add_edge("validate", END)
    return graph.compile()
