# OPA equivalent of policies/default.yaml (for `policy.engine: opa`).
#
#   opa run --server --addr :8181 policies/tourniquet.rego
#
# Input:  {"proposal": {...}, "context": {"environment", "service", "earned_autonomy",
#                                          "blast_radius", "params", "severity"}}
# Output: data.tourniquet.decision = {"decision": "allow|require_approval|deny", "reasons": [...]}
# Tourniquet applies the autonomy cap on top, and fails closed if OPA is unreachable.

package tourniquet

import rego.v1

kill_switch := false

max_blast_radius := 10

allowed_actions := {"rollback_release", "scale_deployment", "toggle_feature_flag", "restart_deployment"}

deny_reasons contains "kill switch is ON" if kill_switch

deny_reasons contains "destructive actions are never automated" if {
	startswith(input.proposal.action, "delete_")
}

deny_reasons contains sprintf("replicas %v outside [1, 50]", [r]) if {
	input.proposal.action == "scale_deployment"
	r := input.context.params.replicas
	r != null
	not between(r, 1, 50)
}

deny_reasons contains sprintf("factor %v outside [0.5, 4]", [f]) if {
	input.proposal.action == "scale_deployment"
	f := input.context.params.factor
	f != null
	not between(f, 0.5, 4)
}

approval_reasons contains "stateful stores always need a human" if endswith(input.context.service, "-db")

approval_reasons contains "SEV1 changes always get a human" if input.context.severity == "sev1"

approval_reasons contains "blast radius too large" if input.context.blast_radius > max_blast_radius

approval_reasons contains "action not on the auto-allow list" if not input.proposal.action in allowed_actions

between(x, lo, hi) if {
	x >= lo
	x <= hi
}

decision := {"decision": "deny", "reasons": deny_reasons} if count(deny_reasons) > 0

decision := {"decision": "require_approval", "reasons": approval_reasons} if {
	count(deny_reasons) == 0
	count(approval_reasons) > 0
}

decision := {"decision": "allow", "reasons": ["rule decision: allow"]} if {
	count(deny_reasons) == 0
	count(approval_reasons) == 0
}
