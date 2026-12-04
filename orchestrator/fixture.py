"""Local T10-a planner fixture and its acceptance checks."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from uuid import UUID, uuid4

from contracts import Subtask, Tier


@dataclass(frozen=True)
class Outcome:
    key: str
    goal: str
    check: str
    context: tuple[str, ...]
    after: tuple[str, ...] = ()
    rubric: str | None = None


@dataclass(frozen=True)
class Request:
    goal: str
    outcomes: tuple[Outcome, ...]


CALCULATOR = Request(
    "Build a calculator with four operations, division-by-zero handling, and tests.",
    (
        Outcome("A", "Expose the four calculator operations",
                'python -c "from calculator import add, subtract, multiply, divide"',
                ("calculator.py",)),
        Outcome("B", "Reject division by zero",
                "Call calculator.divide(1, 0) and verify it raises ZeroDivisionError.",
                ("calculator.py",), ("A",)),
        Outcome("C", "Add passing calculator tests", "python -m unittest test_calculator",
                ("calculator.py", "test_calculator.py"), ("B",)),
    ),
)

NESTED_CALCULATOR_PATH = "src/calculator.py"


def calculator_request(*, nested: bool = False) -> Request:
    if not nested:
        return CALCULATOR

    a, b, c = CALCULATOR.outcomes
    return Request(
        "Build the calculator in src/calculator.py with root test_calculator.py using src.calculator.",
        (
            replace(a, context=(NESTED_CALCULATOR_PATH,),
                    check='Run python -c "from src.calculator import add, subtract, multiply, divide" '
                          'against src/calculator.py.'),
            replace(b, context=(NESTED_CALCULATOR_PATH,),
                    check="In src/calculator.py, verify src.calculator.divide(1, 0) raises ZeroDivisionError."),
            replace(c, context=(NESTED_CALCULATOR_PATH, "test_calculator.py"),
                    check="Run python -m unittest test_calculator against src.calculator (src/calculator.py)."),
        ),
    )


SINGLE = Request(
    "Clarify the setup paragraph in README.md",
    (
        Outcome("A", "Clarify the setup paragraph in README.md",
                "Read README.md and apply the setup paragraph rubric.", ("README.md",),
                rubric="A first-time reader can identify the prerequisite and first command."),
    ),
)


@dataclass(frozen=True)
class Brief:
    outcome: str
    goal: str
    check: str
    context: tuple[str, ...]
    tier: Tier
    after: tuple[str, ...] = ()
    rubric: str | None = None


@dataclass(frozen=True)
class PlanningResponse:
    briefs: tuple[Brief, ...]
    call_id: str
    cost_usd: Decimal


@dataclass(frozen=True)
class Plan:
    subtasks: tuple[Subtask, ...]
    cost_usd: dict[str, Decimal]
    trace: dict[str, str]


class FakePlanner:
    def __init__(self):
        self.calls: list[tuple[str, Tier]] = []
        self.call_id = f"fixture-{uuid4()}"

    def __call__(self, prompt: str, tier: Tier) -> PlanningResponse:
        self.calls.append((prompt, tier))
        briefs = {
            CALCULATOR.goal: (
                Brief("A", "Expose the four calculator operations",
                      'python -c "from calculator import add, subtract, multiply, divide"',
                      ("calculator.py",), "small"),
                Brief("B", "Reject division by zero",
                      "Call calculator.divide(1, 0) and verify it raises ZeroDivisionError.",
                      ("calculator.py",), "small", ("A",)),
                Brief("C", "Add passing calculator tests", "python -m unittest test_calculator",
                      ("calculator.py", "test_calculator.py"), "medium", ("B",)),
            ),
            SINGLE.goal: (
                Brief("A", "Clarify the setup paragraph in README.md",
                      "Read README.md and apply the setup paragraph rubric.",
                      ("README.md",), "small",
                      rubric="A first-time reader can identify the prerequisite and first command."),
            ),
        }[prompt]
        return PlanningResponse(briefs, self.call_id, Decimal("0.000005"))


def plan(
    run_id: UUID,
    request: Request,
    planning_call: Callable[[str, Tier], PlanningResponse],
) -> Plan:
    """Validate a fixture brief before exposing any contract subtasks."""
    response = planning_call(request.goal, "large")
    outcomes = {outcome.key: outcome for outcome in request.outcomes}
    if len(response.briefs) != len(outcomes) or not outcomes:
        raise ValueError("The brief must cover each checkable outcome once")

    tasks: dict[str, Subtask] = {}
    for brief in response.briefs:
        expected = outcomes.get(brief.outcome)
        if expected is None or brief.outcome in tasks:
            raise ValueError(f"Unexpected or duplicate outcome {brief.outcome}")
        if (brief.goal, brief.check, brief.context, brief.after, brief.rubric) != (
            expected.goal, expected.check, expected.context, expected.after, expected.rubric
        ):
            raise ValueError(f"Brief does not match acceptance checks for {brief.outcome}")
        # For these fixtures the context files are the files touched by the brief.
        expected_tier = "medium" if len(expected.context) > 1 else "small"
        if brief.tier != expected_tier or any(parent not in tasks for parent in brief.after):
            raise ValueError(f"Invalid tier or dependency order for {brief.outcome}")
        tasks[brief.outcome] = Subtask(
            id=uuid4(), run_id=run_id, goal=brief.goal, done_when=brief.check,
            tier=brief.tier, depends_on=tuple(tasks[parent].id for parent in brief.after),
            context=brief.context, rubric=brief.rubric,
        )
    return Plan(
        subtasks=tuple(tasks.values()),
        cost_usd={"planning": response.cost_usd, "execution": Decimal("0"),
                  "total": response.cost_usd},
        trace={"session_id": str(run_id), "planning_call_id": response.call_id,
               "tier": "large", "model": "fixture-claude-opus-5-5", "self_check": "passed"},
    )
