"""Which WebSocket addresses go to which consumer.

The same idea as urls.py, but for WebSocket connections instead of
ordinary page requests.
"""

from django.urls import path

from issues.consumers import IssueConsumer

websocket_urlpatterns = [
    path("ws/issues/<str:identifier>/", IssueConsumer.as_asgi()),
]
