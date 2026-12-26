"""Carry the caller's token from the HTTP request into the MCP tools.

MCP tools are plain functions, so they have no request object to read.
An ASGI middleware pulls the Authorization header off each request and
puts the resolved token in a context variable that the tools read.

Every tool therefore acts as the token's owner, with that person's
per-App permissions. An assistant connected with a Developer's token
sees exactly what that Developer would see in the browser.
"""

from contextvars import ContextVar

from asgiref.sync import sync_to_async

_current_token = ContextVar("img_desk_token", default=None)

HEADER_PREFIX = "bearer "


class TokenNotSupplied(Exception):
    pass


class TokenNotValid(Exception):
    pass


def set_token(token):
    return _current_token.set(token)


def reset_token(marker):
    _current_token.reset(marker)


def current_token():
    token = _current_token.get()
    if token is None:
        raise TokenNotSupplied(
            "No access token. Connect with an Authorization: Bearer header. "
            "Create a token on your IMG Desk settings page."
        )
    return token


def current_user():
    return current_token().user


def require_write():
    """Raise unless the caller's token carries the write scope."""
    token = current_token()
    if not token.can_write():
        raise PermissionError(
            "This token is read only. Create a token with the write scope "
            "to change anything."
        )
    return token


class TokenMiddleware:
    """ASGI middleware that resolves the bearer token for each request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw = None
        for name, value in scope.get("headers", []):
            if name.lower() == b"authorization":
                header = value.decode()
                if header.lower().startswith(HEADER_PREFIX):
                    raw = header[len(HEADER_PREFIX):].strip()
                break

        token = None
        if raw:
            token = await sync_to_async(_resolve, thread_sensitive=True)(raw)

        marker = set_token(token)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_token(marker)


def _resolve(raw):
    from accounts.authentication import resolve_token

    try:
        return resolve_token(raw)
    except Exception:
        return None
