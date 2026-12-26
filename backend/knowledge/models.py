from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models

from workspace.models import App


class Workbook(models.Model):
    """The structured record written after an issue is resolved.

    Stored as named fields rather than one block of Markdown, so an AI
    assistant can read the root cause on its own instead of guessing at
    headings inside free text.
    """

    issue = models.OneToOneField(
        "issues.Issue", on_delete=models.CASCADE, related_name="workbook"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="workbooks",
        null=True,
    )

    summary = models.TextField(blank=True, help_text="One or two lines: what this was.")
    symptoms = models.TextField(blank=True, help_text="What the user actually saw.")
    root_cause = models.TextField(blank=True, help_text="Why it broke.")
    affected_components = models.TextField(blank=True)
    steps_taken = models.TextField(
        blank=True, help_text="What was tried, including commands run."
    )
    fix = models.TextField(blank=True, help_text="What finally resolved it.")
    verification = models.TextField(blank=True, help_text="How it was confirmed fixed.")
    prevention = models.TextField(blank=True, help_text="What would stop it recurring.")
    links = models.TextField(blank=True, help_text="Commits, pull requests, logs.")

    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    search_vector = SearchVectorField(null=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        indexes = [GinIndex(fields=["search_vector"])]

    def __str__(self):
        return f"Workbook for {self.issue.identifier}"

    @property
    def app(self):
        return self.issue.app


class Runbook(models.Model):
    """A living per-App guide, assembled from promoted workbook sections."""

    app = models.OneToOneField(App, on_delete=models.CASCADE, related_name="runbook")
    title = models.CharField(max_length=150)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title


class RunbookSection(models.Model):
    """One topic inside a runbook.

    workbook is nullable on purpose: a section was either promoted from a
    workbook, or written straight into the runbook.
    """

    runbook = models.ForeignKey(
        Runbook, on_delete=models.CASCADE, related_name="sections"
    )
    workbook = models.ForeignKey(
        Workbook,
        on_delete=models.SET_NULL,
        related_name="promoted_sections",
        null=True,
        blank=True,
    )
    topic = models.CharField(
        max_length=80, help_text="Deployment, Database, Auth, Common Errors..."
    )
    heading = models.CharField(max_length=200)
    body = models.TextField()
    position = models.PositiveIntegerField(default=0)
    search_vector = SearchVectorField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("topic", "position")
        indexes = [GinIndex(fields=["search_vector"])]

    def __str__(self):
        return f"{self.topic}: {self.heading}"


class GitRepo(models.Model):
    """A repository linked to an App, whose Markdown files are imported."""

    GITHUB = "github"
    GITLAB = "gitlab"
    PROVIDER_CHOICES = [(GITHUB, "GitHub"), (GITLAB, "GitLab")]

    app = models.ForeignKey(App, on_delete=models.CASCADE, related_name="repos")
    provider = models.CharField(
        max_length=20, choices=PROVIDER_CHOICES, default=GITHUB
    )
    url = models.URLField()
    paths = models.TextField(
        blank=True,
        help_text="Comma separated paths to pull, e.g. README.md, docs/",
    )
    last_synced_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.url


class Document(models.Model):
    """A documentation page, either written here or pulled from Git."""

    GIT = "git"
    WRITTEN = "written"
    SOURCE_CHOICES = [(GIT, "Imported from Git"), (WRITTEN, "Written in IMG Desk")]

    app = models.ForeignKey(App, on_delete=models.CASCADE, related_name="documents")
    repo = models.ForeignKey(
        GitRepo,
        on_delete=models.SET_NULL,
        related_name="documents",
        null=True,
        blank=True,
    )
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default=WRITTEN)
    path = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    commit_sha = models.CharField(max_length=40, blank=True)
    is_stale = models.BooleanField(
        default=False,
        help_text="Deleted upstream. Marked rather than removed, so search does "
        "not quietly lose a result.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("app__key", "title")

    def __str__(self):
        return f"{self.app.key}: {self.title}"


class DocSection(models.Model):
    """One section of a document, split at its Markdown headings.

    Indexed separately so a search returns the deployment section of a
    README rather than the whole file.
    """

    document = models.ForeignKey(
        Document, on_delete=models.CASCADE, related_name="sections"
    )
    heading_path = models.CharField(
        max_length=300, help_text="README.md > Deployment > Nginx"
    )
    body = models.TextField()
    position = models.PositiveIntegerField(default=0)
    search_vector = SearchVectorField(null=True, editable=False)

    class Meta:
        ordering = ("document", "position")
        indexes = [GinIndex(fields=["search_vector"])]

    def __str__(self):
        return self.heading_path
