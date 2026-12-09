"""A replayed investigation transcript for `tourniquet demo` (no API key needed).

It walks the same path a good live investigation takes on the bad-deploy scenario:
three hypotheses, targeted queries, one refuted, a runbook match, and a cited diagnosis.
Run `tourniquet demo --live` to have Claude investigate instead.
"""

DEMO_TURNS = [
    {
        "text": "Hypotheses: H1 a recent checkout release broke requests; H2 an upstream dependency "
                "(payments) is degraded; H3 capacity. Checking recent changes and the error signal first.",
        "tool_calls": [
            {"name": "get_recent_deploys", "input": {"service": "*"}},
            {"name": "query_metrics", "input": {"service": "checkout", "metric": "error_rate"}},
        ],
    },
    {
        "text": "A checkout release landed shortly before the spike. Confirming in logs and ruling out payments.",
        "tool_calls": [
            {"name": "query_logs", "input": {"service": "checkout", "pattern": "error|exception", "minutes": 30}},
            {"name": "query_metrics", "input": {"service": "payments", "metric": "latency_p99_ms"}},
        ],
    },
    {
        "text": "Payments latency is at baseline, so H2 is refuted. Looking for a runbook.",
        "tool_calls": [{"name": "search_runbooks", "input": {"query": "error rate spike after deploy"}}],
    },
    {
        "text": "Submitting.",
        "tool_calls": [{
            "name": "submit_diagnosis",
            "input": {
                "summary": "Checkout started returning 5xx right after a release; logs show a "
                           "NullPointerException in the new release's pricing path. Payments is healthy.",
                "root_cause": "Regression in the latest checkout release (PricingClient.applyDiscount NPE)",
                "root_cause_components": ["checkout"],
                "category": "bad_deploy",
                "confidence": 0.86,
                "evidence_ids": ["{{ev:get_recent_deploys}}", "{{ev:query_logs}}", "{{ev:query_metrics}}"],
                "hypotheses": [
                    {"statement": "H1: recent checkout release broke requests", "status": "supported",
                     "confidence": 0.86, "evidence_ids": ["{{ev:get_recent_deploys}}", "{{ev:query_logs}}"]},
                    {"statement": "H2: payments dependency degraded", "status": "refuted", "confidence": 0.05,
                     "evidence_ids": ["{{ev:query_metrics}}"]},
                    {"statement": "H3: capacity / saturation", "status": "open", "confidence": 0.09,
                     "evidence_ids": []},
                ],
                "proposed_actions": [{
                    "action": "rollback_release",
                    "params_json": "{\"service\": \"checkout\"}",
                    "runbook_id": "rb-bad-deploy",
                    "rationale": "Errors began right after the release and the stack trace is in new code.",
                    "evidence_ids": ["{{ev:get_recent_deploys}}", "{{ev:query_logs}}"],
                    "expected_effect": "checkout error_rate back under 2% within minutes",
                }],
            },
        }],
    },
]
