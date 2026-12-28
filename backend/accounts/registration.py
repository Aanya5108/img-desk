"""Signing up with an email address and password."""

import secrets
from datetime import timedelta

from django.contrib.auth import authenticate, login
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import EmailVerification, User
from .tasks import send_verification_code

CODE_LIFETIME = timedelta(minutes=15)
MIN_PASSWORD_LENGTH = 8


def _issue_code(user):
    """Make a fresh six digit code and queue the email with it."""
    code = f"{secrets.randbelow(1000000):06d}"
    verification = EmailVerification.objects.create(
        user=user,
        code=code,
        expires_at=timezone.now() + CODE_LIFETIME,
    )
    send_verification_code.delay(verification.id)
    return verification


@api_view(["POST"])
@permission_classes([AllowAny])
def signup(request):
    """Create an unconfirmed account and email a code to the address."""
    email = (request.data.get("email") or "").strip().lower()
    password = request.data.get("password") or ""
    name = (request.data.get("name") or "").strip()

    if not email or "@" not in email:
        return Response(
            {"detail": "A valid email address is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if len(password) < MIN_PASSWORD_LENGTH:
        return Response(
            {"detail": f"Password must be at least {MIN_PASSWORD_LENGTH} characters."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    existing = User.objects.filter(email=email).first()
    if existing is None:
        user = User.objects.create_user(
            email=email, password=password, name=name, auth_source=User.EMAIL
        )
        user.is_active = False
        user.save(update_fields=["is_active"])
        _issue_code(user)
    elif not existing.is_active:
        _issue_code(existing)

    return Response(
        {"detail": "If that address can be registered, a code has been sent to it."},
        status=status.HTTP_202_ACCEPTED,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def verify_email(request):
    """Confirm an address with the code that was emailed to it."""
    email = (request.data.get("email") or "").strip().lower()
    code = (request.data.get("code") or "").strip()

    user = User.objects.filter(email=email).first()
    verification = None
    if user is not None:
        verification = (
            EmailVerification.objects.filter(user=user, code=code)
            .order_by("-created_at")
            .first()
        )

    if verification is None or not verification.is_valid:
        return Response(
            {"detail": "That code is not valid, or it has expired."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    verification.used_at = timezone.now()
    verification.save(update_fields=["used_at"])
    user.is_active = True
    user.save(update_fields=["is_active"])
    return Response({"detail": "Address confirmed. You can sign in now."})


@api_view(["POST"])
@permission_classes([AllowAny])
def email_login(request):
    """Sign in with an email address and password."""
    email = (request.data.get("email") or "").strip().lower()
    password = request.data.get("password") or ""

    user = authenticate(request, username=email, password=password)
    if user is None:
        return Response(
            {"detail": "That email address and password do not match an account."},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    login(request, user)
    return Response({"detail": "Signed in.", "email": user.email})
