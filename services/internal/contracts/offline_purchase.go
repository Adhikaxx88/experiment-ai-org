package contracts

const OfflinePurchaseMode = "offline-purchase-v1"
const OfflinePurchaseResource Key = "store.approved.simulation"

// OfflinePurchaseAction is the sole immutable action admitted by this
// offline mode. The caller supplies a durably bound task, never case guesses.
func OfflinePurchaseAction(run, task UUID) ActionRequest {
	return ActionRequest{SchemaVersion: "1.0", RunID: run, TaskID: task, Actor: "buyer", Tool: "create_order",
		Resource: OfflinePurchaseResource, Args: Arguments{InputRefs: []Key{"quote"}, AmountCents: 80000}, IdempotencyKey: Key(task)}
}
