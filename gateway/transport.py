"""Run-bound, synchronous Gateway transport for local integration fixtures."""

from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from typing import TYPE_CHECKING

from .budget import GatewayBudget

if TYPE_CHECKING:
    from contracts import RunRecord
    from psycopg import Connection


@dataclass(frozen=True, slots=True)
class CompletionReceipt:
    native_request_id: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    routed_model: str


def read_native_spend(db: "Connection", key_hash: str, native_request_id: str) -> tuple | None:
    """Read the native spend log once. The proxy writes it asynchronously."""
    return db.execute(
        """SELECT spend, prompt_tokens, completion_tokens, total_tokens
           FROM "LiteLLM_SpendLogs" WHERE api_key = %s AND request_id = %s AND spend IS NOT NULL""",
        (key_hash, native_request_id),
    ).fetchone()


class RunTransport:
    def __init__(
        self, gateway: GatewayBudget, run: "RunRecord", models: list[str], budget_usd: Decimal,
    ):
        self._gateway = gateway
        self._key = gateway.create_run_key(run, models, budget_usd)
        self._key_hash = sha256(self._key.encode()).hexdigest()

    def __call__(
        self, model: str, messages: list[dict], max_tokens: int,
    ) -> tuple[str, CompletionReceipt]:
        response, routed_model = self._gateway.complete_with_route(self._key, model, messages, max_tokens)
        if not routed_model:
            raise ValueError("Proxy response did not identify the routed deployment")
        usage = response["usage"]
        return response["choices"][0]["message"]["content"], CompletionReceipt(
            native_request_id=response["id"],
            input_tokens=usage["prompt_tokens"],
            output_tokens=usage["completion_tokens"],
            total_tokens=usage["total_tokens"],
            routed_model=routed_model,
        )

    def settled_cost(self, db: "Connection", receipt: CompletionReceipt) -> Decimal | None:
        """Return the actual charge, or None while the native row is unavailable."""
        row = read_native_spend(db, self._key_hash, receipt.native_request_id)
        if row is None:
            return None
        cost, input_tokens, output_tokens, total_tokens = row
        if (input_tokens, output_tokens, total_tokens) != (
            receipt.input_tokens, receipt.output_tokens, receipt.total_tokens,
        ):
            raise ValueError("Native spend usage does not match the completion receipt")
        return Decimal(str(cost))
