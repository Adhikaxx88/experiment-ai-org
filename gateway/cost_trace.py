"""Persist and trace a settled attempt in the T09-a fixture."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from contracts import Attempt, RunRecord
from langsmith import Client
from psycopg import Connection

from .transport import CompletionReceipt


@dataclass(frozen=True)
class TraceContext:
    session_id: UUID
    tags: list[str]
    start: datetime
    end: datetime


def create_ledger(db: Connection) -> None:
    with db.transaction():
        db.execute("CREATE SCHEMA gateway_t09")
        db.execute("""
            CREATE TABLE gateway_t09.runs (
                id uuid PRIMARY KEY,
                opening_spend numeric NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE gateway_t09.attempts (
                id uuid PRIMARY KEY,
                run_id uuid NOT NULL REFERENCES gateway_t09.runs(id),
                subtask_id uuid NOT NULL,
                native_request_id text UNIQUE,
                routed_model text,
                tier text NOT NULL,
                attempt_no integer NOT NULL,
                cost_usd numeric NOT NULL,
                input_tokens integer NOT NULL,
                output_tokens integer NOT NULL,
                total_tokens integer NOT NULL
            )
        """)


def record_attempt(
    db: Connection, client: Client, run: RunRecord, attempt: Attempt,
    opening_spend: Decimal, usage: dict[str, int], trace: TraceContext,
    *, receipt: CompletionReceipt | None = None,
) -> None:
    native_request_id = receipt.native_request_id if receipt else None
    routed_model = receipt.routed_model if receipt else attempt.model
    if receipt and (receipt.input_tokens, receipt.output_tokens, receipt.total_tokens) != (
        usage["input_tokens"], usage["output_tokens"], usage["total_tokens"],
    ):
        raise ValueError("Attempt usage does not match the completion receipt")

    with db.transaction():
        db.execute(
            """INSERT INTO gateway_t09.runs (id, opening_spend) VALUES (%s, %s)
               ON CONFLICT (id) DO NOTHING""",
            (run.id, opening_spend),
        )
        stored_opening = db.execute(
            "SELECT opening_spend FROM gateway_t09.runs WHERE id = %s", (run.id,),
        ).fetchone()[0]
        if stored_opening != opening_spend:
            raise ValueError("Run opening spend changed between attempts")
        db.execute("""
            INSERT INTO gateway_t09.attempts (
                id, run_id, subtask_id, native_request_id, routed_model, tier, attempt_no, cost_usd,
                input_tokens, output_tokens, total_tokens
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            attempt.id, run.id, attempt.subtask_id, native_request_id, routed_model, attempt.tier,
            attempt.attempt_no, attempt.cost_usd,
            usage["input_tokens"], usage["output_tokens"], usage["total_tokens"],
        ))

    client.create_run(
        id=attempt.id,
        name=run.goal,
        session_id=trace.session_id,
        tags=trace.tags,
        inputs={"model": routed_model},
        outputs={"usage_metadata": usage},
        run_type="llm",
        start_time=trace.start,
        end_time=trace.end,
        extra={"metadata": {
            "run_name": run.goal,
            "run_id": str(run.id),
            "subtask_id": str(attempt.subtask_id),
            "tier": attempt.tier,
            "attempt": attempt.attempt_no,
            "cost_usd": str(attempt.cost_usd),
            **({"native_request_id": native_request_id} if receipt else {}),
        }},
    )
