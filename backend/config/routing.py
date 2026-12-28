"""Which WebSocket addresses go to which consumer."""

from django.urls import path

from issues.consumers import IssueConsumer

websocket_urlpatterns = [
    path("ws/issues/<str:identifier>/", IssueConsumer.as_asgi()),
]
