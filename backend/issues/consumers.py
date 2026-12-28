"""The live half of the app.

A consumer is to a WebSocket what a view is to an HTTP request, except
that it stays open for as long as the browser is connected. Anything
broadcast to its group is pushed straight down to that browser.
"""

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from workspace.permissions import visible_issues


class IssueConsumer(AsyncJsonWebsocketConsumer):
    """Live updates for one issue."""

    async def connect(self):
        self.user = self.scope.get("user")
        self.identifier = self.scope["url_route"]["kwargs"]["identifier"]

        if self.user is None or not self.user.is_authenticated:
            await self.close(code=4401)
            return

        if not await self._may_watch():
            await self.close(code=4403)
            return

        self.group = f"issue.{self.identifier}"
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        group = getattr(self, "group", None)
        if group is not None:
            await self.channel_layer.group_discard(group, self.channel_name)

    @database_sync_to_async
    def _may_watch(self):
        """Reuse the same permission filter the REST API uses.

        A reporter can only watch an issue they raised, exactly as they
        can only read one they raised. The rule is not rewritten here.
        """
        return visible_issues(self.user).filter(identifier=self.identifier).exists()

    async def issue_event(self, event):
        """Run when something is broadcast to this issue's group."""
        await self.send_json(event["payload"])
