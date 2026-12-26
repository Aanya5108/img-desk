from django.conf import settings
from django.db import models


class App(models.Model):
    """A system IMG maintains: Chakra, Channel i, Noticeboard, the main site."""

    key = models.CharField(
        max_length=10,
        unique=True,
        help_text="Short prefix used in issue identifiers, e.g. CHK.",
    )
    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    issue_counter = models.PositiveIntegerField(
        default=0,
        help_text="Last issue number used for this App.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name

    def next_identifier(self):
        """Reserve and return the next identifier for this App, e.g. CHK-142."""
        self.issue_counter = models.F("issue_counter") + 1
        self.save(update_fields=["issue_counter"])
        self.refresh_from_db(fields=["issue_counter"])
        return f"{self.key}-{self.issue_counter}"


class Membership(models.Model):
    """A role held by one user on one App.

    A role belongs to the pair (user, App), not to the user, so the same
    person can be a Maintainer on one App and a Developer on another.
    """

    ADMIN = "admin"
    MAINTAINER = "maintainer"
    DEVELOPER = "developer"
    REPORTER = "reporter"
    VIEWER = "viewer"
    ROLE_CHOICES = [
        (ADMIN, "Admin"),
        (MAINTAINER, "App Maintainer"),
        (DEVELOPER, "Developer"),
        (REPORTER, "Reporter"),
        (VIEWER, "Viewer"),
    ]

    # Roles that may work on issues rather than only raise them.
    STAFF_ROLES = (ADMIN, MAINTAINER, DEVELOPER)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    app = models.ForeignKey(App, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=REPORTER)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "app")
        ordering = ("app__name", "user__email")

    def __str__(self):
        return f"{self.user.email} - {self.get_role_display()} on {self.app.key}"


class Label(models.Model):
    """A free-form tag, defined separately for each App."""

    app = models.ForeignKey(App, on_delete=models.CASCADE, related_name="labels")
    name = models.CharField(max_length=50)
    colour = models.CharField(max_length=7, default="#888888")

    class Meta:
        unique_together = ("app", "name")
        ordering = ("app__key", "name")

    def __str__(self):
        return f"{self.app.key}: {self.name}"
