"""Compile a case-specific plan returned by a protected Broker model action."""
import http.client
import json
from typing import Callable, TypedDict

from deepagents import create_deep_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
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


class CasePlanningModel(BaseChatModel):
    """A planning invocation is bound to one approved input at the Broker."""
    execute: Callable[[], str]

    @property
    def _llm_type(self):
        return "nusa-codex-broker"

    def bind_tools(self, tools, **kwargs):
        # Model output is strictly a text plan. No framework tool calls are issued.
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.execute()))])


def compile_planner(model_action, repair_action=None):
    """model_action is a bound Broker action for this run's approved goal input."""
    def propose(state: PlanningState):
        model = CasePlanningModel(execute=lambda: model_action(UUID(state["run_id"])))
        agent = create_deep_agent(model=model, name="case_planner")
        reply = agent.invoke({"messages": [{"role": "user", "content": "Plan the bound case."}]})
        return {"model_output": reply["messages"][-1].content}

    def validate(state: PlanningState):
        agents = tuple(Agent.model_validate(agent) for agent in state["agents"])
        run = UUID(state["run_id"])
        def assignments_for(output: str) -> tuple[Assignment, ...]:
            return assign(run, Plan.model_validate_json(output), agents)

        try:
            assignments = assignments_for(state["model_output"])
        except ValueError:
            if repair_action is None:
                raise
            assignments = assignments_for(repair_action(run))
        return {"assignments": [item.model_dump(mode="json") for item in assignments]}

    graph = StateGraph(PlanningState)
    graph.add_node("propose", propose)
    graph.add_node("validate", validate)
    graph.add_edge(START, "propose")
    graph.add_edge("propose", "validate")
    graph.add_edge("validate", END)
    return graph.compile()
