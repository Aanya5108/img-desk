"""Pushing changes out to everyone watching an issue."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def broadcast_issue(issue, kind, payload=None):
    """Send one event to everyone watching this issue."""
    layer = get_channel_layer()
    if layer is None:
        return

    body = {"kind": kind, "issue": issue.identifier}
    if payload:
        body.update(payload)

    async_to_sync(layer.group_send)(
        f"issue.{issue.identifier}",
        {"type": "issue.event", "payload": body},
    )
