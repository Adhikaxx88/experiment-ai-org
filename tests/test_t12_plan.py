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

    def test_graph_validates_case_specific_model_output(self):
        from worker.orchestrator.planner import compile_planner
        run = uuid4()
        plan = Plan(tasks=(self.task("acoustic"), self.task("analysis", "acoustic")))
        calls = []
        def propose(run_id):
            calls.append(run_id)
            return plan.model_dump_json()
        graph = compile_planner(propose)
        result = graph.invoke({"run_id": str(run), "agents": [
            {"actor": "specialist", "model_alias": "small", "capabilities": ["metrology"]}
        ]})
        self.assertEqual(calls, [run])
        self.assertEqual([row["task"]["key"] for row in result["assignments"]], ["acoustic", "analysis"])

    def test_one_repair_only_after_completed_invalid_proposal(self):
        from worker.orchestrator.planner import compile_planner, PlanningBlocked

        run = uuid4()
        state = {"run_id": str(run), "agents": [
            {"actor": "specialist", "model_alias": "small", "capabilities": ["metrology"]}]}
        calls = []
        def repair(run_id):
            calls.append(run_id)
            return Plan(tasks=(self.task("measure"),)).model_dump_json()
        result = compile_planner(lambda _: "{}", repair).invoke(state)
        self.assertEqual(result["assignments"][0]["task"]["key"], "measure")
        def denied(_):
            raise PlanningBlocked("denied")
        with self.assertRaises(PlanningBlocked):
            compile_planner(denied, repair).invoke(state)
        self.assertEqual(calls, [run])
