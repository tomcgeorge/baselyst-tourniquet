"""Tourniquet guard: a Claude Code PreToolUse hook that blocks destructive shell commands.

Reads the hook payload on stdin. Exit code 2 blocks the call and shows stderr to Claude.
Changes to production should go through Tourniquet's typed, policy-gated actions instead.
Standard library only, so it runs without installing anything.
"""

from __future__ import annotations

import json
import re
import sys

BLOCK = [
    (r"\bkubectl\s+delete\b", "kubectl delete"),
    (r"\bkubectl\s+drain\b", "kubectl drain"),
    (r"\bkubectl\s+scale\b.*--replicas[= ]0\b", "scale to zero"),
    (r"\bhelm\s+(uninstall|delete)\b", "helm uninstall"),
    (r"\bterraform\s+(destroy|apply)\b.*-auto-approve", "unattended terraform"),
    (r"\baws\s+\S+\s+(delete|terminate|remove)-", "AWS delete/terminate"),
    (r"\baz\s+.*\bdelete\b", "Azure delete"),
    (r"\bgcloud\s+.*\bdelete\b", "GCP delete"),
    (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+/(\s|$)", "rm -rf /"),
    (r"\b(DROP|TRUNCATE)\s+(TABLE|DATABASE|SCHEMA)\b", "destructive SQL"),
    (r"(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b", "pipe to shell"),
    (r"\bgit\s+push\b.*--force\b", "force push"),
]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    if payload.get("tool_name") != "Bash":
        return 0
    cmd = (payload.get("tool_input") or {}).get("command", "")
    for pattern, label in BLOCK:
        if re.search(pattern, cmd, re.IGNORECASE):
            print(
                f"Blocked by Tourniquet guard ({label}). Propose a catalog action and let policy decide: "
                "use the tourniquet MCP `policy_check` tool or `tourniquet policy-check`.",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
