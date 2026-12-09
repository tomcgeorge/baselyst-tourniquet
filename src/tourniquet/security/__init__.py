"""Treat everything the agent reads (logs, tickets, wikis) as untrusted input."""

from tourniquet.security.untrusted import redact_secrets, scan_for_injection, wrap_untrusted

__all__ = ["redact_secrets", "scan_for_injection", "wrap_untrusted"]
