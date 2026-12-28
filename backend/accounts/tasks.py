"""Background jobs about accounts."""

from celery import shared_task
from django.core.mail import send_mail

from .models import EmailVerification


@shared_task
def send_verification_code(verification_id):
    """Email somebody the six digit code that confirms their address."""
    verification = (
        EmailVerification.objects.filter(id=verification_id)
        .select_related("user")
        .first()
    )
    if verification is None:
        return "verification no longer exists"

    send_mail(
        subject="Your IMG Desk confirmation code",
        message=(
            f"Your confirmation code is {verification.code}\n\n"
            "It stops working in 15 minutes. If you did not ask to "
            "register with IMG Desk, you can ignore this message."
        ),
        from_email=None,
        recipient_list=[verification.user.email],
    )
    return f"sent code to {verification.user.email}"
