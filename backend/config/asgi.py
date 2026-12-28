"""ASGI entry point.

Three things share one address:

  /mcp        the MCP server, over Streamable HTTP
  /           everything else, which is Django
  ws://...    WebSockets, handled by Channels

ProtocolTypeRouter sits on top and sends each incoming connection to the
right one based on what kind of connection it is. Ordinary requests and
the server's own startup go to Starlette, which holds the MCP server and
Django. WebSocket connections go to Channels.

The "lifespan" entry matters: it is the startup and shutdown signal, and
it is what starts the MCP session manager. Without it a client connecting
to /mcp gets "Task group is not initialized".

Run it with:  uvicorn config.asgi:application --reload
"""

import contextlib
import os
from collections.abc import AsyncIterator

from django.core.asgi import get_asgi_application
from starlette.applications import Starlette
from starlette.routing import Mount

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django_application = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from config.routing import websocket_urlpatterns  # noqa: E402
from mcp_server.auth import TokenMiddleware  # noqa: E402
from mcp_server.server import mcp  # noqa: E402


@contextlib.asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


http_application = Starlette(
    routes=[
        Mount("/mcp", app=TokenMiddleware(mcp.streamable_http_app())),
        Mount("/", app=django_application),
    ],
    lifespan=lifespan,
)

application = ProtocolTypeRouter(
    {
        "http": http_application,
        "websocket": AuthMiddlewareStack(URLRouter(websocket_urlpatterns)),
        "lifespan": http_application,
    }
)
