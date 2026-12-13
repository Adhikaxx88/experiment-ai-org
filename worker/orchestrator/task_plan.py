"""Validate a proposed decomposition against a trusted catalogue before scheduling."""
from graphlib import TopologicalSorter
from typing import Annotated
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,63}$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProposalTask(StrictModel):
    key: Key
    objective: Description
    done_when: tuple[Description, ...] = Field(min_length=1, max_length=16)
    capability: Key
    depends_on: tuple[Key, ...] = Field(default=(), max_length=64)


class Plan(StrictModel):
    tasks: tuple[ProposalTask, ...] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_graph(self):
        dependencies = {task.key: task.depends_on for task in self.tasks}
        if len(dependencies) != len(self.tasks):
            raise ValueError("duplicate task key")
        for parents in dependencies.values():
            if len(parents) != len(set(parents)) or set(parents).difference(dependencies):
                raise ValueError("duplicate or unknown dependency")
        tuple(TopologicalSorter(dependencies).static_order())
        return self


class Agent(StrictModel):
    actor: Key
    model_alias: Key
    capabilities: frozenset[Key]


class Assignment(StrictModel):
    task_id: UUID
    task: ProposalTask
    actor: Key
    model_alias: Key


def assign(run_id: UUID, plan: Plan, agents: tuple[Agent, ...]) -> tuple[Assignment, ...]:
    """Balance eligible assignments; stable IDs survive replay and process restart."""
    loads = {agent.actor: 0 for agent in agents}
    if len(loads) != len(agents):
        raise ValueError("duplicate catalogue actor")
    result = []
    for task in plan.tasks:
        eligible = [agent for agent in agents if task.capability in agent.capabilities]
        if not eligible:
            raise ValueError(f"no authorized agent for {task.key}")
        selected = min(eligible, key=lambda agent: (loads[agent.actor], agent.actor))
        loads[selected.actor] += 1
        result.append(Assignment(task_id=uuid5(run_id, task.key), task=task,
                                 actor=selected.actor, model_alias=selected.model_alias))
    return tuple(result)
