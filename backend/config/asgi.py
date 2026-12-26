"""ASGI entry point.

Two applications live side by side here:

  /mcp  the MCP server, over Streamable HTTP
  /     everything else, which is Django

The MCP server's own lifespan never runs once it is mounted inside
another application, so the session manager is started here instead.
Without this, a client connecting to /mcp gets "Task group is not
initialized".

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

from mcp_server.auth import TokenMiddleware  # noqa: E402
from mcp_server.server import mcp  # noqa: E402


@contextlib.asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


application = Starlette(
    routes=[
        Mount("/mcp", app=TokenMiddleware(mcp.streamable_http_app())),
        Mount("/", app=django_application),
    ],
    lifespan=lifespan,
)
