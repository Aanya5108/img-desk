"""Background jobs about issues."""

from celery import shared_task
from django.core.mail import send_mail

from accounts.models import Notification


@shared_task
def send_notification_email(notification_id):
    """Email the person a notification was created for."""
    notification = Notification.objects.filter(id=notification_id).first()
    if notification is None:
        return "notification no longer exists"

    if notification.issue is not None:
        subject = f"[{notification.issue.identifier}] {notification.issue.title}"
    else:
        subject = "IMG Desk notification"

    send_mail(
        subject=subject,
        message=notification.message,
        from_email=None,
        recipient_list=[notification.user.email],
    )
    return f"emailed {notification.user.email}"


@shared_task
def escalate_incident(issue_id):
    """Tell the App's maintainers that an incident was never acknowledged."""
    from issues.models import Issue
    from workspace.models import Membership

    issue = Issue.objects.filter(id=issue_id).select_related("app").first()
    if issue is None or not issue.is_incident:
        return "not an incident any more"
    if issue.acknowledged_at is not None:
        return "already acknowledged, nothing to do"

    memberships = Membership.objects.filter(
        app=issue.app, role__in=(Membership.ADMIN, Membership.MAINTAINER)
    ).select_related("user")

    count = 0
    for membership in memberships:
        notification = Notification.objects.create(
            user=membership.user,
            issue=issue,
            kind=Notification.ESCALATED,
            message=f"{issue.identifier} has not been acknowledged yet.",
        )
        send_notification_email.delay(notification.id)
        count += 1
    return f"escalated {issue.identifier} to {count} maintainers"
