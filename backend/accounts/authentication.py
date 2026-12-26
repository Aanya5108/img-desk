"""Authenticate a request using a Personal Access Token.

Used by the MCP server, and available to the REST API so both doors
resolve to the same user with the same per-App permissions. An assistant
connected with a Developer's token sees exactly what that Developer
would see in the browser, and no more.
"""

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import PersonalAccessToken

HEADER_PREFIX = "Bearer "


class PersonalAccessTokenAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header.startswith(HEADER_PREFIX):
            return None

        raw_token = header[len(HEADER_PREFIX):].strip()
        token = resolve_token(raw_token)
        request.auth_token = token
        return (token.user, token)

    def authenticate_header(self, request):
        return self.keyword


def resolve_token(raw_token):
    """Return the PersonalAccessToken for a raw token, or raise.

    Only the hash is stored, so the raw token is hashed and compared.
    """
    if not raw_token:
        raise AuthenticationFailed("No token supplied.")

    token = PersonalAccessToken.objects.filter(
        token_hash=PersonalAccessToken.hash_token(raw_token)
    ).select_related("user").first()

    if token is None:
        raise AuthenticationFailed("Unknown token.")
    if token.revoked_at is not None:
        raise AuthenticationFailed("This token has been revoked.")
    if token.expires_at is not None and timezone.now() >= token.expires_at:
        raise AuthenticationFailed("This token has expired.")
    if not token.user.is_active:
        raise AuthenticationFailed("This account is disabled.")

    PersonalAccessToken.objects.filter(pk=token.pk).update(
        last_used_at=timezone.now()
    )
    return token
