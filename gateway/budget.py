"""Call LiteLLM with one budgeted virtual key shared by a run."""

import json
from decimal import Decimal
from math import isfinite
from typing import TYPE_CHECKING
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if TYPE_CHECKING:
    from contracts import RunRecord


class BudgetExceeded(Exception):
    """The proxy stopped the run's request before provider dispatch."""


class GatewayBudget:
    def __init__(self, proxy_url: str, master_key: str):
        self._proxy_url = proxy_url.rstrip("/")
        self._master_key = master_key

    def create_run_key(self, run: "RunRecord", models: list[str], budget_usd: Decimal) -> str:
        """Provision once at run setup and share the returned key across calls."""
        cap = float(budget_usd)
        if not isfinite(cap) or cap <= 0 or not models:
            raise ValueError("A run key requires a positive finite budget and allowed models")
        response, _ = self._post("/key/generate", self._master_key, {
            "models": models,
            "max_budget": cap,
            "metadata": {"run_id": str(run.id)},
        })
        return response["key"]

    def complete(self, key: str, model: str, messages: list[dict], max_tokens: int) -> dict:
        response, _ = self.complete_with_route(key, model, messages, max_tokens)
        return response

    def complete_with_route(
        self, key: str, model: str, messages: list[dict], max_tokens: int,
    ) -> tuple[dict, str | None]:
        if max_tokens <= 0:
            raise ValueError("A budgeted completion requires positive max_tokens")
        try:
            return self._post("/v1/chat/completions", key, {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
            })
        except HTTPError as error:
            if error.code == 422 and json.load(error).get("error", {}).get("type") == "budget_exceeded":
                raise BudgetExceeded("Run budget exhausted") from None
            raise

    def _post(self, path: str, key: str, payload: dict) -> tuple[dict, str | None]:
        request = Request(
            self._proxy_url + path,
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        with urlopen(request, timeout=15) as response:
            return json.load(response), response.headers.get("x-litellm-model-name")
