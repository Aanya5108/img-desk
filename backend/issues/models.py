from django.conf import settings
from django.db import models, transaction

from workspace.models import App, Label


class Issue(models.Model):
    """One unit of work on an App. An incident is an Issue with extra fields."""

    # Internal statuses. Reporters never see these directly.
    TRIAGE = "triage"
    BACKLOG = "backlog"
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    DONE = "done"
    CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (TRIAGE, "Triage"),
        (BACKLOG, "Backlog"),
        (TODO, "Todo"),
        (IN_PROGRESS, "In Progress"),
        (IN_REVIEW, "In Review"),
        (DONE, "Done"),
        (CANCELLED, "Cancelled"),
    ]

    # The three steps a reporter is shown, and how statuses map onto them.
    # Kept here, in one place, so the portal and the emails cannot disagree.
    REPORTER_RECEIVED = "Received"
    REPORTER_IN_PROGRESS = "In Progress"
    REPORTER_RESOLVED = "Resolved"
    REPORTER_CLOSED = "Closed without a fix"
    REPORTER_STATUS_MAP = {
        TRIAGE: REPORTER_RECEIVED,
        BACKLOG: REPORTER_RECEIVED,
        TODO: REPORTER_RECEIVED,
        IN_PROGRESS: REPORTER_IN_PROGRESS,
        IN_REVIEW: REPORTER_IN_PROGRESS,
        DONE: REPORTER_RESOLVED,
        CANCELLED: REPORTER_CLOSED,
    }

    URGENT = "urgent"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"
    PRIORITY_CHOICES = [
        (URGENT, "Urgent"),
        (HIGH, "High"),
        (MEDIUM, "Medium"),
        (LOW, "Low"),
        (NONE, "None"),
    ]

    BUG = "bug"
    CONTENT_UPDATE = "content_update"
    USER_DATA_CHANGE = "user_data_change"
    FEATURE_REQUEST = "feature_request"
    INCIDENT = "incident"
    TYPE_CHOICES = [
        (BUG, "Bug"),
        (CONTENT_UPDATE, "Content Update"),
        (USER_DATA_CHANGE, "User Data Change"),
        (FEATURE_REQUEST, "Feature Request"),
        (INCIDENT, "Something is Down"),
    ]

    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"
    SEVERITY_CHOICES = [(SEV1, "SEV1"), (SEV2, "SEV2"), (SEV3, "SEV3")]

    app = models.ForeignKey(App, on_delete=models.CASCADE, related_name="issues")
    identifier = models.CharField(max_length=20, unique=True, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    affected_url = models.URLField(blank=True)

    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=BUG)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=TRIAGE)
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default=NONE)

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reported_issues",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_issues",
        null=True,
        blank=True,
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        related_name="sub_issues",
        null=True,
        blank=True,
    )
    labels = models.ManyToManyField(Label, related_name="issues", blank=True)
    due_date = models.DateField(null=True, blank=True)

    # Incident fields. An incident is an Issue, not a separate table.
    is_incident = models.BooleanField(default=False)
    severity = models.CharField(
        max_length=10, choices=SEVERITY_CHOICES, null=True, blank=True
    )
    declared_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="acknowledged_incidents",
        null=True,
        blank=True,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["app", "status"]),
            models.Index(fields=["assignee"]),
        ]

    def __str__(self):
        return f"{self.identifier} {self.title}"

    def save(self, *args, **kwargs):
        if not self.identifier:
            with transaction.atomic():
                app = App.objects.select_for_update().get(pk=self.app_id)
                app.issue_counter += 1
                app.save(update_fields=["issue_counter"])
                self.identifier = f"{app.key}-{app.issue_counter}"
        super().save(*args, **kwargs)

    @property
    def reporter_status(self):
        """What the reporter portal shows instead of the internal status."""
        return self.REPORTER_STATUS_MAP.get(self.status, self.REPORTER_RECEIVED)

    @property
    def time_to_acknowledge(self):
        """Computed, never stored, so it cannot drift from what happened."""
        if self.declared_at and self.acknowledged_at:
            return self.acknowledged_at - self.declared_at
        return None

    @property
    def time_to_resolve(self):
        if self.declared_at and self.resolved_at:
            return self.resolved_at - self.declared_at
        return None


class Comment(models.Model):
    """A message on an issue, visible either to everyone or to IMG only."""

    PUBLIC = "public"
    INTERNAL = "internal"
    VISIBILITY_CHOICES = [(PUBLIC, "Public"), (INTERNAL, "Internal")]

    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="comments"
    )
    body = models.TextField()
    visibility = models.CharField(
        max_length=10, choices=VISIBILITY_CHOICES, default=PUBLIC
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.visibility} comment on {self.issue.identifier}"


class Activity(models.Model):
    """An append-only record of every change to an issue.

    Nothing here is ever edited or deleted. The incident timings are
    calculated from these rows rather than stored on the issue.
    """

    issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="activities"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="activities",
        null=True,
    )
    verb = models.CharField(max_length=50)
    field_name = models.CharField(max_length=50, blank=True)
    old_value = models.CharField(max_length=255, blank=True)
    new_value = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        verbose_name_plural = "activities"

    def __str__(self):
        return f"{self.verb} on {self.issue.identifier}"


class Attachment(models.Model):
    """A file attached to an issue."""

    issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="attachments"
    )
    file = models.FileField(upload_to="attachments/%Y/%m/")
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    is_sensitive = models.BooleanField(
        default=False,
        help_text="Hidden from MCP output unless the token has the sensitive scope.",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.original_name or str(self.file)


class IssueRelation(models.Model):
    """A link between two issues."""

    RELATES_TO = "relates_to"
    BLOCKS = "blocks"
    DUPLICATES = "duplicates"
    KIND_CHOICES = [
        (RELATES_TO, "Relates to"),
        (BLOCKS, "Blocks"),
        (DUPLICATES, "Duplicates"),
    ]

    from_issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="relations_from"
    )
    to_issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="relations_to"
    )
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=RELATES_TO)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("from_issue", "to_issue", "kind")

    def __str__(self):
        return f"{self.from_issue.identifier} {self.kind} {self.to_issue.identifier}"


class IncidentUpdate(models.Model):
    """A timestamped update posted while an incident is being handled.

    Separate from comments because this is the public narrative of the
    incident, and is what a status page would render.
    """

    INVESTIGATING = "investigating"
    IDENTIFIED = "identified"
    MONITORING = "monitoring"
    RESOLVED = "resolved"
    STATE_CHOICES = [
        (INVESTIGATING, "Investigating"),
        (IDENTIFIED, "Identified"),
        (MONITORING, "Monitoring"),
        (RESOLVED, "Resolved"),
    ]

    issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="incident_updates"
    )
    state = models.CharField(max_length=20, choices=STATE_CHOICES)
    body = models.TextField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.get_state_display()} on {self.issue.identifier}"
