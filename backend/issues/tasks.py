"""Background jobs about issues.

Everything here runs inside the Celery worker, not inside a web request,
so nobody sits waiting for it. Code queues a job by calling
some_task.delay(...) instead of calling the function directly.
"""

from celery import shared_task
from django.core.mail import send_mail

from accounts.models import Notification


@shared_task
def send_notification_email(notification_id):
    """Email the person a notification was created for.

    The job is handed an id rather than the object itself, because a job
    travels to the worker as plain JSON text and a database object cannot
    be written as JSON. Looking it up here also means the worker reads the
    current row rather than a stale copy.
    """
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
    """Tell the App's maintainers that an incident was never acknowledged.

    Queued with a delay when an incident is declared. By the time it runs
    somebody may already have acknowledged it, so it checks first and
    quietly does nothing in that case.
    """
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
