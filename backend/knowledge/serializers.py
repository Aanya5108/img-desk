from rest_framework import serializers

from .models import Document, DocSection, Runbook, RunbookSection, Workbook

WORKBOOK_FIELDS = (
    "summary",
    "symptoms",
    "root_cause",
    "affected_components",
    "steps_taken",
    "fix",
    "verification",
    "prevention",
    "links",
)


class WorkbookSerializer(serializers.ModelSerializer):
    issue = serializers.CharField(source="issue.identifier", read_only=True)
    app = serializers.CharField(source="issue.app.key", read_only=True)
    author_email = serializers.EmailField(source="author.email", read_only=True)

    class Meta:
        model = Workbook
        fields = (
            ("id", "issue", "app", "author_email")
            + WORKBOOK_FIELDS
            + ("is_published", "published_at", "created_at", "updated_at")
        )
        read_only_fields = ("id", "is_published", "published_at")


class WorkbookDraftSerializer(serializers.Serializer):
    """Every field optional, so a draft can be filled in a bit at a time."""

    summary = serializers.CharField(required=False, allow_blank=True)
    symptoms = serializers.CharField(required=False, allow_blank=True)
    root_cause = serializers.CharField(required=False, allow_blank=True)
    affected_components = serializers.CharField(required=False, allow_blank=True)
    steps_taken = serializers.CharField(required=False, allow_blank=True)
    fix = serializers.CharField(required=False, allow_blank=True)
    verification = serializers.CharField(required=False, allow_blank=True)
    prevention = serializers.CharField(required=False, allow_blank=True)
    links = serializers.CharField(required=False, allow_blank=True)


class RunbookSectionSerializer(serializers.ModelSerializer):
    from_workbook = serializers.CharField(
        source="workbook.issue.identifier", read_only=True, default=None
    )

    class Meta:
        model = RunbookSection
        fields = ("id", "topic", "heading", "body", "position", "from_workbook")


class RunbookSerializer(serializers.ModelSerializer):
    app = serializers.CharField(source="app.key", read_only=True)
    sections = RunbookSectionSerializer(many=True, read_only=True)

    class Meta:
        model = Runbook
        fields = ("id", "app", "title", "updated_at", "sections")


class DocSectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocSection
        fields = ("id", "heading_path", "body", "position")


class DocumentSerializer(serializers.ModelSerializer):
    app = serializers.CharField(source="app.key", read_only=True)
    sections = DocSectionSerializer(many=True, read_only=True)

    class Meta:
        model = Document
        fields = (
            "id", "app", "title", "path", "source", "is_stale",
            "updated_at", "sections",
        )
