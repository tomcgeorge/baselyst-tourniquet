"""Approval channels: how a human says yes or no to a proposed action."""

from tourniquet.approvals.base import (
    ApprovalChannel,
    AutoApprove,
    AutoDeny,
    CLIApproval,
    FileInbox,
    InboxApproval,
)

__all__ = ["ApprovalChannel", "AutoApprove", "AutoDeny", "CLIApproval", "FileInbox", "InboxApproval"]
