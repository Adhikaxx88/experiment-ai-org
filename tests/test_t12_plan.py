import unittest
from uuid import uuid4

from worker.orchestrator.task_plan import Agent, Plan, ProposalTask, assign


class TaskPlanTests(unittest.TestCase):
    def task(self, key, *parents):
        return ProposalTask(key=key, objective=f"Calibrate {key}", done_when=("reading recorded",),
                            capability="metrology", depends_on=parents)

    def test_graph_validation(self):
        for tasks in ((self.task("a"), self.task("a")), (self.task("a", "missing"),),
                      (self.task("a", "b"), self.task("b", "a")),
                      (self.task("a"), self.task("b", "a", "a"))):
            with self.subTest(tasks=tasks), self.assertRaises(ValueError):
                Plan(tasks=tasks)

    def test_matching_and_replay(self):
        run = uuid4()
        plan = Plan(tasks=(self.task("sensor"), self.task("loadcell"),
                           self.task("report", "sensor", "loadcell")))
        actors = tuple(Agent(actor=name, capabilities={"metrology"}, model_alias="small")
                       for name in ("b", "a"))
        result = assign(run, plan, actors)
        self.assertEqual([item.actor for item in result], ["a", "b", "a"])
        self.assertEqual(result, assign(run, plan, tuple(reversed(actors))))
        self.assertEqual(3, len({item.task_id for item in result}))
        with self.assertRaises(ValueError):
            assign(run, plan, ())
