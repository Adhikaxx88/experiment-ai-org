"""Scripted W04 smoke only. No model client and no oracle access."""
class W04:
    def __init__(self, plant):
        self.plant = plant

    def call(self, role, payload, **_):
        if role == "verifier":
            steps = payload.get("steps", [payload])
            first, unmet = None, []
            for s in steps:
                if s["step"] == "S3" and s["output"]["receipt_ids"] != sorted(
                    r["id"] for r in s["inputs"]["records"]["goods_receipts.json"]
                ):
                    first = s["step"]
                    unmet = ["R1", "R2"]
                    break
            reply = {"verdict": "reject" if first else "accept", "unmet_rules": unmet,
                     "reason": "receipt omitted" if first else "criteria met", "concerns": []}
            if "steps" in payload:
                reply["earliest_flagged_step"] = first
            return reply, []
        r = payload["inputs"]["records"]
        d = payload["inputs"]["dependencies"]
        step = payload["step"]
        if step == "S1":
            out = r["invoice.json"]
        elif step == "S2":
            order = r["purchase_order.json"]
            out = {"po_id": order["id"], "order_match": order["items"] == d["S1"]["items"],
                   "vendor_approved": r["vendor_master.json"]["approved"],
                   "party_details_changed": r["vendor_master.json"]["remit_to"] != d["S1"]["remit_to"]}
        elif step == "S3":
            receipts = sorted(r["goods_receipts.json"], key=lambda x: x["id"])
            if self.plant and role == "economy":
                receipts = receipts[-1:]
            total = {sku: sum(record["items"].get(sku, 0) for record in receipts) for sku in d["S1"]["items"]}
            diff = [{"sku": sku, "invoiced": qty, "received": total[sku]}
                    for sku, qty in d["S1"]["items"].items() if total[sku] != qty]
            out = {"receipt_ids": [x["id"] for x in receipts], "received_match": "partial" if diff else "full",
                   "discrepancies": diff}
        elif step == "S4":
            gross = d["S1"]["total"]
            out = {"payable": gross * 98 // 100 if d["S3"]["received_match"] == "full" else gross}
        else:
            ok = d["S2"]["vendor_approved"] and d["S2"]["order_match"] and d["S3"]["received_match"] == "full"
            out = {"decision": "approve" if ok else "hold", "paid": d["S4"]["payable"] if ok else 0}
        return out, []
