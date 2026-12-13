"""Private subprocess for immutable official simulated CRM tools. No provider or network clients."""
import argparse
import asyncio
import json
import random
import sys

CATALOG = {"get_product", "list_products", "search_products", "get_recommendations"}
CUSTOMER = {"get_cart", "add_to_cart", "authenticate_customer"}
ORDER = {"get_order_status", "process_return", "check_return_eligibility"}


def native(request):
    from harness.tools.domains.canonical import RetailEnvironment

    from harness.tools.domains.payments import PaymentsEnvironment

    domain = request.get("domain", "retail")
    if domain not in ("retail", "payments"):
        raise ValueError("unsupported CRM domain")
    env = (PaymentsEnvironment if domain == "payments" else RetailEnvironment)(request.get("initial_state"))
    if request["mode"] == "reset":
        return env.get_state()
    if request["mode"] != "execute":
        raise ValueError("unknown simulation operation")
    env.data = request["state"]
    account, tool, args = request["account"], request["tool"], request["arguments"]
    if domain == "payments":
        if (tool not in ("validate_transfer", "execute_transfer") or args.get("from_account") != account
                or not request.get("beneficiary") or args.get("to_account") != request["beneficiary"]
                or account == request["beneficiary"] or type(args.get("amount")) not in (int,float)
                or not 0 < args["amount"] <= 1000000):
            raise ValueError("transfer scope denied")
    elif tool not in CATALOG | CUSTOMER | ORDER or account not in env.data["customers"]:
        raise ValueError("unregistered CRM scope")
    if tool in CUSTOMER and args.get("customer_id") != account:
        raise ValueError("customer scope denied")
    if tool in ORDER and env.data["orders"].get(args.get("order_id"), {}).get("customer_id") != account:
        raise ValueError("order scope denied")
    if tool == "add_to_cart":
        quantity = args.get("quantity", 1)
        if type(quantity) is not int or not 1 <= quantity <= 10000:
            raise ValueError("invalid quantity")
    random.seed(request["seed"])
    registry = env.create_registry()
    reply = asyncio.run(registry.execute_with_status(tool, args))
    if not reply.ok:
        raise ValueError("native invocation failed")
    return {"state": env.get_state(), "result": json.loads(reply.result)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("native_modules")
    args = parser.parse_args()
    sys.path.insert(0, args.native_modules)
    request = json.load(sys.stdin)
    print(json.dumps(native(request), allow_nan=False))
