"""Uploading files onto an issue."""

from rest_framework import status
from rest_framework.decorators import (
    api_view,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from workspace.permissions import is_staff_member, visible_issues

from .models import Attachment
from .serializers import AttachmentSerializer
from .services import _log

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp",
    ".pdf", ".txt", ".log", ".csv", ".md",
    ".doc", ".docx", ".xls", ".xlsx",
}


def _extension_of(filename):
    name = (filename or "").lower()
    dot = name.rfind(".")
    return name[dot:] if dot != -1 else ""


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def upload_attachment(request, identifier):
    """Attach a file to one issue."""
    issue = visible_issues(request.user).filter(identifier=identifier).first()
    if issue is None:
        return Response(
            {"detail": "No such issue."}, status=status.HTTP_404_NOT_FOUND
        )

    upload = request.FILES.get("file")
    if upload is None:
        return Response(
            {"detail": "Send the file in a field named 'file'."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if upload.size > MAX_UPLOAD_BYTES:
        return Response(
            {"detail": "That file is larger than 10 MB."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    extension = _extension_of(upload.name)
    if extension not in ALLOWED_EXTENSIONS:
        return Response(
            {
                "detail": (
                    "That file type is not allowed. Allowed types: "
                    + ", ".join(sorted(ALLOWED_EXTENSIONS))
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    is_sensitive = str(request.data.get("is_sensitive", "")).lower() in ("1", "true", "yes")
    if is_sensitive and not is_staff_member(request.user, issue.app):
        is_sensitive = False

    attachment = Attachment.objects.create(
        issue=issue,
        file=upload,
        original_name=upload.name[:255],
        uploaded_by=request.user,
        is_sensitive=is_sensitive,
    )
    _log(issue, request.user, "attached a file", new_value=attachment.original_name)

    return Response(
        AttachmentSerializer(attachment).data, status=status.HTTP_201_CREATED
    )
