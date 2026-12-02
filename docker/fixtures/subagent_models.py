from collections.abc import Sequence

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

visits = []


class FixtureModel(BaseChatModel):
    tag: str

    @property
    def _llm_type(self):
        return "nusagent-fixture"

    def bind_tools(self, tools: Sequence, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if self.tag == "parent":
            if isinstance(messages[-1], ToolMessage):
                response = AIMessage(content="Parent finished.")
            else:
                response = AIMessage(content="", tool_calls=[
                    {
                        "name": "task",
                        "args": {"description": f"Identify {name}.", "subagent_type": name},
                        "id": name,
                    }
                    for name in ("alpha", "beta")
                ])
        else:
            visits.append(self.tag)
            response = AIMessage(content=f"Reached {self.tag}")
        return ChatResult(generations=[ChatGeneration(message=response)])


if __name__ == "__main__":
    agent = create_deep_agent(
        model=FixtureModel(tag="parent"),
        subagents=[
            {"name": name, "description": f"Identify {name}.", "system_prompt": "Reply once.",
             "model": FixtureModel(tag=f"model-{name}")}
            for name in ("alpha", "beta")
        ],
    )
    run = agent.invoke({"messages": [HumanMessage(content="Run both fixtures.")]})
    observed = {
        message.tool_call_id: message.content
        for message in run["messages"] if isinstance(message, ToolMessage)
    }
    print(f"Tool results: {observed}")
    print(f"Child model invocations: {sorted(visits)}")
    assert observed == {"alpha": "Reached model-alpha", "beta": "Reached model-beta"}
    assert sorted(visits) == ["model-alpha", "model-beta"]
