from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from .checks import public_inputs, public_metadata, validate_output
from .tasks import descendants

SETUPS = ("premium_only", "economy_only", "gate_all", "gate_dependent", "gate_end", "gate_all_no_escalation")

def plan_gates(steps, order, setup):
    if setup in {"gate_all", "gate_all_no_escalation"}:
        return set(order)
    if setup != "gate_dependent":
        return set()
    exposure = descendants(steps, order)
    ranked = sorted(order, key=lambda step: -len(exposure[step]))
    return set(ranked[:2 if len(order) == 5 else 1])

class Engine:
    def __init__(self, workflow, agent, journal, oracle, setup, k, human_cost):
        self.cfg, self.steps, self.order, self.records = workflow
        self.agent, self.journal, self.oracle = agent, journal, oracle
        if setup not in SETUPS or type(k) is not int or k < 1:
            raise ValueError("invalid setup or attempt limit")
        if setup in {"gate_all", "gate_dependent"} and k < 2:
            raise ValueError("escalation setups need at least two total attempts")
        self.setup, self.k, self.human_cost = setup, k, human_cost
        self.gates = plan_gates(self.steps, self.order, setup)

    def vote(self, step, payload, ids, phase):
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = [pool.submit(self.journal.call, self.agent, f"{step}:{phase}:v{i}", "verifier",
                                deepcopy(payload)) for i in range(3)]
            verdicts = [job.result() for job in jobs]
        for v in verdicts:
            if (not isinstance(v, dict) or v.get("verdict") not in {"accept", "reject"}
                    or not isinstance(v.get("unmet_rules"), list)
                    or any(not isinstance(r, str) or r not in ids for r in v["unmet_rules"])
                    or not isinstance(v.get("reason"), str)):
                raise ValueError("invalid verifier verdict")
            if bool(v["unmet_rules"]) != (v["verdict"] == "reject"):
                raise ValueError("inconsistent verifier verdict")
            if step == "END" and ((v["verdict"] == "reject" and v.get("earliest_flagged_step") not in self.steps)
                                  or (v["verdict"] == "accept" and v.get("earliest_flagged_step") is not None)):
                raise ValueError("invalid end-verifier step")
        return sum(v["verdict"] == "accept" for v in verdicts) >= 2, verdicts

    def do_step(self, step, accepted, phase, start_attempt=0, seed_feedback=None):
        spec = self.steps[step]
        inputs = public_inputs(spec, self.records, accepted)
        valid = spec["validation"]
        rules = spec["rules"]
        feedback = seed_feedback
        escalated = False
        for n in range(start_attempt + 1, self.k + 1):
            initial = "premium" if phase == "redo" or self.setup == "premium_only" else "economy"
            role = "premium" if escalated else initial
            payload = {"step": step, "rules": rules, "inputs": inputs, "output_schema": spec["schema"],
                       "validation": public_metadata(valid), "feedback": feedback}
            result = self.journal.call(self.agent, f"{step}:{phase}:a{n}", role, payload,
                                       checks=valid)
            checks = validate_output(spec["schema"], result, valid)
            ok = all(c["passed"] for c in checks)
            panel = []
            if not ok:
                feedback = [c for c in checks if not c["passed"]]
            elif step in self.gates:
                ok, panel = self.vote(step, {"step": step, "rules": rules, "inputs": inputs, "output": result,
                                             "validation_results": checks}, set(rules), f"{phase}:a{n}")
                if not ok:
                    feedback = [{"unmet_rules": v["unmet_rules"], "reason": v["reason"]}
                                for v in panel if v["verdict"] == "reject"]
                    escalated = self.setup in {"gate_all", "gate_dependent"}
            self.journal.event(f"{step}:{phase}:a{n}:decision", "attempt",
                               {"step": step, "phase": phase, "role": role, "accepted": ok,
                                "output": result, "validation": checks, "votes": panel})
            if ok:
                return result, role, n
        corrected = self.oracle(step)
        if not all(c["passed"] for c in validate_output(spec["schema"], corrected, valid)):
            raise ValueError("invalid exception output")
        self.journal.event(f"{step}:{phase}:exception", "exception",
                           {"step": step, "human_cost": self.human_cost})
        return corrected, "exception", self.k

    def initial(self, step, state):
        accepted, roles, attempts = (dict(state.get(k, {})) for k in ("accepted", "roles", "attempts"))
        accepted[step], roles[step], attempts[step] = self.do_step(step, accepted, "initial")
        return {"accepted": accepted, "roles": roles, "attempts": attempts}

    def finish(self, state):
        accepted, roles, attempts = (dict(state[k]) for k in ("accepted", "roles", "attempts"))
        if self.setup == "gate_end":
            block = []
            for step in self.order:
                spec = self.steps[step]
                block.append({"step": step, "rules": spec["rules"],
                              "inputs": public_inputs(spec, self.records, accepted),
                              "output": accepted[step],
                              "validation_results": validate_output(spec["schema"], accepted[step], spec["validation"])})
            ok, votes = self.vote("END", {"steps": block}, set().union(*(self.steps[s]["rules"] for s in self.order)), "initial")
            self.journal.event("end:decision", "end_verdict", {"accepted": ok, "votes": votes})
            if not ok:
                start = min(self.order.index(v["earliest_flagged_step"]) for v in votes if v["verdict"] == "reject")
                flagged = self.order[start]
                redo = descendants(self.steps, self.order)[flagged] | {flagged}
                for step in self.order:
                    if step not in redo:
                        continue
                    accepted[step], roles[step], attempts[step] = self.do_step(
                        step, accepted, "redo", start_attempt=attempts[step],
                        seed_feedback=[v["reason"] for v in votes if v["verdict"] == "reject"])
        result = {"workflow": self.cfg["id"], "setup": self.setup,
                  "outputs": accepted, "roles": roles, "attempts": attempts}
        self.journal.event("completed", "completed", result)
        return result

def run_graph(engine):
    # Use the same pure transitions as the offline entry point. The journal
    # durably restores each submitted result and blocks uncertain dispatches.
    import os
    import sqlite3
    from contextlib import closing
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import StateGraph, START, END
    from typing import TypedDict
    class State(TypedDict, total=False):
        accepted: dict
        roles: dict
        attempts: dict
        result: dict
    graph = StateGraph(State)
    prev = START
    for step in engine.order:
        node = f"step_{step}"
        def action(state, step=step):
            return engine.initial(step, state)
        graph.add_node(node, action)
        graph.add_edge(prev, node)
        prev = node
    graph.add_node("finish", lambda state: {"result": engine.finish(state)})
    graph.add_edge(prev, "finish")
    graph.add_edge("finish", END)
    checkpoint = engine.journal.directory / "graph.sqlite3"
    fd = os.open(checkpoint, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(checkpoint, check_same_thread=False)) as db:
        app = graph.compile(checkpointer=SqliteSaver(db))
        config = {"configurable": {"thread_id": "workflow"}}
        snapshot = app.get_state(config)
        if "result" in snapshot.values:
            return snapshot.values["result"]
        return app.invoke(None if snapshot.next else {}, config=config)["result"]
