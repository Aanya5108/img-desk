"""All the rules about issues live here.

The REST API, the MCP tools and the background tasks all call these
functions rather than writing to the models directly. That way a status
change made by an AI assistant goes through exactly the same checks and
side effects as one made by clicking in the browser.
"""

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Notification
from workspace.permissions import is_maintainer, is_member, is_staff_member

from .broadcast import broadcast_issue
from .models import Activity, Comment, IncidentUpdate, Issue
from .tasks import escalate_incident, send_notification_email

TRACKED_FIELDS = ("status", "priority", "assignee", "severity", "due_date")


def _log(issue, actor, verb, field_name="", old_value="", new_value=""):
    """Write one row to the append-only activity log."""
    return Activity.objects.create(
        issue=issue,
        actor=actor,
        verb=verb,
        field_name=field_name,
        old_value="" if old_value is None else str(old_value),
        new_value="" if new_value is None else str(new_value),
    )


def _notify(user, issue, kind, message):
    """Create the in-app notification and queue the email for it.

    The email is queued with on_commit rather than straight away. Most of
    the functions below run inside a transaction, so until that
    transaction commits the new row is invisible to everything else. The
    Celery worker is a separate program and can pick the job up within
    milliseconds, find no such notification, and send nothing. on_commit
    holds the job back until the write is really saved, and drops it if
    the transaction is rolled back.
    """
    if user is None:
        return None
    notification = Notification.objects.create(
        user=user, issue=issue, kind=kind, message=message
    )
    transaction.on_commit(
        lambda: send_notification_email.delay(notification.id)
    )
    return notification


def _broadcast_later(issue, kind, payload=None):
    """Push a live update, once the change is safely saved.

    Same reasoning as the email above: a browser told about a change
    before it is committed could fetch the old data back.
    """
    transaction.on_commit(lambda: broadcast_issue(issue, kind, payload))


# ---------------------------------------------------------------- create


@transaction.atomic
def create_issue(actor, app, title, description="", type=Issue.BUG, affected_url=""):
    """Raise a new issue. Everything starts in Triage.

    Choosing "Something is Down" creates an incident immediately rather
    than letting it wait in a queue.
    """
    if not is_member(actor, app):
        raise PermissionDenied("You are not a member of this App.")

    is_incident = type == Issue.INCIDENT
    issue = Issue.objects.create(
        app=app,
        title=title,
        description=description,
        type=type,
        affected_url=affected_url,
        reporter=actor,
        status=Issue.TRIAGE,
        priority=Issue.URGENT if is_incident else Issue.NONE,
        is_incident=is_incident,
        severity=Issue.SEV2 if is_incident else None,
        declared_at=timezone.now() if is_incident else None,
    )
    _log(issue, actor, "created", new_value=Issue.TRIAGE)

    if is_incident:
        _log(issue, actor, "declared incident", field_name="severity",
             new_value=Issue.SEV2)
        for membership in app.memberships.filter(role__in=("admin", "maintainer")):
            _notify(
                membership.user, issue, Notification.ESCALATED,
                f"{issue.identifier} declared as an incident",
            )
        _schedule_escalation(issue)
    return issue


def _schedule_escalation(issue):
    """Check back later to see whether anyone acknowledged the incident."""
    delay_seconds = getattr(settings, "INCIDENT_ESCALATION_MINUTES", 15) * 60
    transaction.on_commit(
        lambda: escalate_incident.apply_async(
            args=[issue.id], countdown=delay_seconds
        )
    )


# ---------------------------------------------------------------- update


@transaction.atomic
def update_issue(actor, issue, **changes):
    """Change fields on an issue, logging each one and enforcing the rules."""
    if not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only App members working on issues can change them.")

    new_status = changes.get("status")
    if new_status == Issue.DONE:
        _check_can_close(issue)

    touched = []
    for field in TRACKED_FIELDS:
        if field not in changes:
            continue
        old = getattr(issue, field)
        new = changes[field]
        if old == new:
            continue
        setattr(issue, field, new)
        touched.append(field)
        _log(
            issue, actor, f"changed {field}", field_name=field,
            old_value=_label(old), new_value=_label(new),
        )

        if field == "assignee" and new is not None:
            _notify(
                new, issue, Notification.ASSIGNED,
                f"{issue.identifier} was assigned to you",
            )
        if field == "status":
            _notify(
                issue.reporter, issue, Notification.STATUS_CHANGED,
                f"{issue.identifier} is now {issue.reporter_status}",
            )

    if "labels" in changes:
        issue.labels.set(changes["labels"])
        touched.append("labels")
        _log(issue, actor, "changed labels", field_name="labels")

    if new_status == Issue.DONE and issue.is_incident and not issue.resolved_at:
        issue.resolved_at = timezone.now()
        touched.append("resolved_at")

    if touched:
        issue.save()
        _broadcast_later(issue, "issue.updated", {"fields": touched})
    return issue


def _label(value):
    """Readable value for the activity log."""
    if value is None:
        return ""
    if hasattr(value, "email"):
        return value.email
    return str(value)


def _check_can_close(issue):
    """An incident cannot be marked Done without a published workbook.

    Enforced here rather than in the UI, so it holds whether the change
    comes from the web app or from an MCP call.
    """
    if not issue.is_incident:
        return
    workbook = getattr(issue, "workbook", None)
    if workbook is None or not workbook.is_published:
        raise ValidationError(
            "This incident cannot be closed until a published workbook "
            "is linked to it."
        )


# ---------------------------------------------------------------- triage


@transaction.atomic
def accept_issue(actor, issue, priority=None, assignee=None, status=Issue.TODO):
    """Maintainer accepts an issue out of Triage."""
    if not is_maintainer(actor, issue.app):
        raise PermissionDenied("Only a Maintainer can triage issues.")
    changes = {"status": status}
    if priority is not None:
        changes["priority"] = priority
    if assignee is not None:
        changes["assignee"] = assignee
    issue = update_issue(actor, issue, **changes)
    _log(issue, actor, "accepted from triage")
    return issue


@transaction.atomic
def decline_issue(actor, issue, reason):
    """Maintainer declines an issue, with a reason the reporter sees."""
    if not is_maintainer(actor, issue.app):
        raise PermissionDenied("Only a Maintainer can decline issues.")
    issue.status = Issue.CANCELLED
    issue.save(update_fields=["status"])
    _log(issue, actor, "declined", field_name="status", new_value=Issue.CANCELLED)
    Comment.objects.create(
        issue=issue, author=actor, body=f"Declined: {reason}",
        visibility=Comment.PUBLIC,
    )
    _notify(
        issue.reporter, issue, Notification.STATUS_CHANGED,
        f"{issue.identifier} was declined",
    )
    return issue


@transaction.atomic
def merge_issue(actor, issue, into_issue):
    """Mark an issue as a duplicate of another and close it."""
    from .models import IssueRelation

    if not is_maintainer(actor, issue.app):
        raise PermissionDenied("Only a Maintainer can merge issues.")
    IssueRelation.objects.get_or_create(
        from_issue=issue, to_issue=into_issue, kind=IssueRelation.DUPLICATES
    )
    issue.status = Issue.CANCELLED
    issue.save(update_fields=["status"])
    _log(issue, actor, "merged", new_value=into_issue.identifier)
    return issue


@transaction.atomic
def reopen_issue(actor, issue):
    """The reporter can reopen their own issue if the fix did not work."""
    if actor != issue.reporter and not is_maintainer(actor, issue.app):
        raise PermissionDenied("Only the reporter can reopen this issue.")
    if issue.status not in (Issue.DONE, Issue.CANCELLED):
        raise ValidationError("Only a resolved or closed issue can be reopened.")

    issue.status = Issue.TRIAGE
    issue.resolved_at = None
    issue.save(update_fields=["status", "resolved_at"])
    _log(issue, actor, "reopened", field_name="status", new_value=Issue.TRIAGE)
    _notify(
        issue.assignee, issue, Notification.STATUS_CHANGED,
        f"{issue.identifier} was reopened by the reporter",
    )
    return issue


# -------------------------------------------------------------- comments


@transaction.atomic
def add_comment(actor, issue, body, visibility=Comment.PUBLIC):
    """Post a comment. Only staff may post internal ones."""
    if not is_member(actor, issue.app):
        raise PermissionDenied("You are not a member of this App.")
    if visibility == Comment.INTERNAL and not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only IMG members can post internal comments.")

    comment = Comment.objects.create(
        issue=issue, author=actor, body=body, visibility=visibility
    )
    _log(issue, actor, f"commented ({visibility})")

    if visibility == Comment.PUBLIC and issue.reporter != actor:
        _notify(
            issue.reporter, issue, Notification.REPLIED,
            f"New reply on {issue.identifier}",
        )
    if issue.assignee and issue.assignee != actor:
        _notify(
            issue.assignee, issue, Notification.REPLIED,
            f"New comment on {issue.identifier}",
        )

    _broadcast_later(
        issue,
        "comment.added",
        {"comment_id": comment.id, "visibility": comment.visibility},
    )
    return comment


# ------------------------------------------------------------- incidents


@transaction.atomic
def declare_incident(actor, issue, severity=Issue.SEV2):
    if not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only App members working on issues can do this.")
    issue.is_incident = True
    issue.severity = severity
    issue.declared_at = issue.declared_at or timezone.now()
    issue.priority = Issue.URGENT
    issue.save(update_fields=["is_incident", "severity", "declared_at", "priority"])
    _log(issue, actor, "declared incident", field_name="severity",
         new_value=severity)
    _schedule_escalation(issue)
    _broadcast_later(issue, "incident.declared", {"severity": severity})
    return issue


@transaction.atomic
def acknowledge_incident(actor, issue):
    """A person confirms they have seen the incident, stopping escalation."""
    if not issue.is_incident:
        raise ValidationError("This issue is not an incident.")
    if not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only App members working on issues can do this.")
    if issue.acknowledged_at:
        return issue

    issue.acknowledged_at = timezone.now()
    issue.acknowledged_by = actor
    issue.save(update_fields=["acknowledged_at", "acknowledged_by"])
    _log(issue, actor, "acknowledged")
    _broadcast_later(issue, "incident.acknowledged")
    return issue


@transaction.atomic
def post_incident_update(actor, issue, state, body):
    """Add to the live timeline shown during an incident."""
    if not issue.is_incident:
        raise ValidationError("This issue is not an incident.")
    if not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only App members working on issues can do this.")

    update = IncidentUpdate.objects.create(
        issue=issue, state=state, body=body, author=actor
    )
    _log(issue, actor, f"posted incident update ({state})")

    if state == IncidentUpdate.RESOLVED and not issue.resolved_at:
        issue.resolved_at = timezone.now()
        issue.save(update_fields=["resolved_at"])

    _broadcast_later(issue, "incident.update", {"state": state})
    return update


@transaction.atomic
def link_commit(actor, issue, url, kind="commit"):
    """Attach a commit or pull request link to an issue.

    The link goes on the workbook when there is one, so it ends up in the
    permanent record rather than only in the activity log.
    """
    if not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only App members working on issues can do this.")

    label = "Pull request" if kind == "pr" else "Commit"
    _log(issue, actor, f"linked {kind}", field_name="links", new_value=url)

    workbook = getattr(issue, "workbook", None)
    if workbook is not None:
        existing = workbook.links or ""
        if url not in existing:
            workbook.links = f"{existing}\n{label}: {url}".strip()
            workbook.save(update_fields=["links"])
    else:
        Comment.objects.create(
            issue=issue,
            author=actor,
            body=f"{label}: {url}",
            visibility=Comment.INTERNAL,
        )
    return issue
