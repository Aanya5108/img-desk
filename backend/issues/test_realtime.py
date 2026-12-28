"""Tests for the live update layer."""

from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings

from config.routing import websocket_urlpatterns

from . import services
from .broadcast import broadcast_issue
from .tests import make_world

IN_MEMORY_LAYER = {
    "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}
}


@override_settings(CHANNEL_LAYERS=IN_MEMORY_LAYER)
class LiveUpdateTests(TransactionTestCase):
    def setUp(self):
        self.app, self.people = make_world()
        self.issue = services.create_issue(
            self.people["reporter"], self.app, "Testing live updates"
        )
        self.identifier = self.issue.identifier

    async def _connect_as(self, user):
        communicator = WebsocketCommunicator(
            URLRouter(websocket_urlpatterns),
            f"/ws/issues/{self.identifier}/",
        )
        communicator.scope["user"] = user
        connected, _ = await communicator.connect()
        return communicator, connected

    async def test_a_member_of_the_app_can_watch_an_issue(self):
        communicator, connected = await self._connect_as(self.people["developer"])
        self.assertTrue(connected)
        await communicator.disconnect()

    async def test_somebody_outside_the_app_is_refused(self):
        communicator, connected = await self._connect_as(self.people["outsider"])
        self.assertFalse(connected, "an outsider must not be able to listen")
        await communicator.disconnect()

    async def test_a_change_reaches_everyone_watching(self):
        communicator, connected = await self._connect_as(self.people["developer"])
        self.assertTrue(connected)

        await sync_to_async(broadcast_issue)(
            self.issue, "issue.updated", {"fields": ["status"]}
        )

        message = await communicator.receive_json_from(timeout=5)
        self.assertEqual(message["kind"], "issue.updated")
        self.assertEqual(message["issue"], self.identifier)
        self.assertEqual(message["fields"], ["status"])

        await communicator.disconnect()
