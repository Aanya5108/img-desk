from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from workspace.permissions import role_on
from workspace.models import App

from .models import Notification, PersonalAccessToken


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """Who the caller is, and their role on each App.

    Also the four profile statistics, counted from the issue and
    workbook tables rather than stored anywhere.
    """
    user = request.user
    from issues.models import Issue
    from knowledge.models import Workbook

    resolved = Issue.objects.filter(assignee=user, status=Issue.DONE)
    durations = [
        (issue.resolved_at - issue.created_at).total_seconds() / 3600
        for issue in resolved
        if issue.resolved_at
    ]

    return Response(
        {
            "email": user.email,
            "name": user.name,
            "auth_source": user.auth_source,
            "roles": {
                app.key: role_on(user, app)
                for app in App.objects.filter(memberships__user=user)
            },
            "stats": {
                "issues_raised": Issue.objects.filter(reporter=user).count(),
                "issues_resolved": resolved.count(),
                "workbooks_written": Workbook.objects.filter(author=user).count(),
                "average_hours_to_resolve": (
                    round(sum(durations) / len(durations), 1) if durations else None
                ),
            },
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def tokens(request):
    """List the caller's MCP tokens, or issue a new one.

    The raw token is returned exactly once, at creation. Only its hash
    is stored, so it cannot be shown again.
    """
    if request.method == "GET":
        return Response(
            [
                {
                    "id": token.id,
                    "name": token.name,
                    "scope": token.scope,
                    "created_at": token.created_at,
                    "last_used_at": token.last_used_at,
                    "revoked": token.revoked_at is not None,
                }
                for token in request.user.tokens.all()
            ]
        )

    token, raw = PersonalAccessToken.issue(
        user=request.user,
        name=request.data.get("name", "Unnamed token"),
        scope=request.data.get("scope", PersonalAccessToken.READ),
    )
    return Response(
        {
            "id": token.id,
            "name": token.name,
            "scope": token.scope,
            "token": raw,
            "warning": "Copy this now. It will not be shown again.",
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def revoke_token(request, pk):
    token = request.user.tokens.filter(pk=pk).first()
    if token is None:
        return Response({"detail": "Not found."}, status=404)
    token.revoked_at = timezone.now()
    token.save(update_fields=["revoked_at"])
    return Response({"detail": "Revoked."})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mcp_setup(request):
    """What the user needs to connect an AI assistant to IMG Desk.

    The PS asks for a setup page showing the exact command, so that
    connecting an assistant is copy and paste rather than
    documentation reading.
    """
    base = request.build_absolute_uri("/mcp").replace("http://", "http://")
    return Response(
        {
            "server_url": base,
            "transport": "streamable-http",
            "claude_code_command": (
                f'claude mcp add --transport http img-desk {base} '
                f'--header "Authorization: Bearer YOUR_TOKEN"'
            ),
            "json_config": {
                "mcpServers": {
                    "img-desk": {
                        "type": "http",
                        "url": base,
                        "headers": {"Authorization": "Bearer YOUR_TOKEN"},
                    }
                }
            },
            "note": (
                "Create a token on the tokens endpoint and paste it in place "
                "of YOUR_TOKEN. The assistant then acts as you, with your "
                "per-App permissions."
            ),
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def notifications(request):
    if request.method == "POST":
        request.user.notifications.filter(is_read=False).update(is_read=True)
        return Response({"detail": "All marked as read."})

    return Response(
        [
            {
                "id": note.id,
                "kind": note.kind,
                "message": note.message,
                "issue": note.issue.identifier if note.issue else None,
                "is_read": note.is_read,
                "created_at": note.created_at,
            }
            for note in request.user.notifications.all()[:50]
        ]
    )
