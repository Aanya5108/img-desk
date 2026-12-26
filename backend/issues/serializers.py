from rest_framework import serializers

from workspace.models import Label
from workspace.serializers import LabelSerializer

from .models import Activity, Attachment, Comment, IncidentUpdate, Issue


class PersonSerializer(serializers.Serializer):
    """A user as seen from an issue: just enough to show who it is."""

    id = serializers.IntegerField(read_only=True)
    email = serializers.EmailField(read_only=True)
    name = serializers.CharField(read_only=True)


class CommentSerializer(serializers.ModelSerializer):
    author = PersonSerializer(read_only=True)

    class Meta:
        model = Comment
        fields = ("id", "author", "body", "visibility", "created_at")
        read_only_fields = ("id", "author", "created_at")


class ActivitySerializer(serializers.ModelSerializer):
    actor = PersonSerializer(read_only=True)

    class Meta:
        model = Activity
        fields = (
            "id",
            "actor",
            "verb",
            "field_name",
            "old_value",
            "new_value",
            "created_at",
        )


class IncidentUpdateSerializer(serializers.ModelSerializer):
    author = PersonSerializer(read_only=True)

    class Meta:
        model = IncidentUpdate
        fields = ("id", "state", "body", "author", "created_at")
        read_only_fields = ("id", "author", "created_at")


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attachment
        fields = ("id", "file", "original_name", "is_sensitive", "uploaded_at")


class IssueListSerializer(serializers.ModelSerializer):
    """The compact form used in lists and boards."""

    app = serializers.CharField(source="app.key", read_only=True)
    assignee = PersonSerializer(read_only=True)
    reporter = PersonSerializer(read_only=True)
    labels = LabelSerializer(many=True, read_only=True)

    class Meta:
        model = Issue
        fields = (
            "id",
            "identifier",
            "app",
            "title",
            "type",
            "status",
            "priority",
            "assignee",
            "reporter",
            "labels",
            "is_incident",
            "severity",
            "due_date",
            "created_at",
            "updated_at",
        )


class IssueDetailSerializer(IssueListSerializer):
    """The full issue, including everything the viewer is allowed to see."""

    comments = serializers.SerializerMethodField()
    activities = ActivitySerializer(many=True, read_only=True)
    incident_updates = IncidentUpdateSerializer(many=True, read_only=True)
    attachments = AttachmentSerializer(many=True, read_only=True)
    reporter_status = serializers.CharField(read_only=True)
    sub_issues = serializers.SerializerMethodField()
    time_to_acknowledge = serializers.SerializerMethodField()
    time_to_resolve = serializers.SerializerMethodField()
    has_published_workbook = serializers.SerializerMethodField()

    class Meta(IssueListSerializer.Meta):
        fields = IssueListSerializer.Meta.fields + (
            "description",
            "affected_url",
            "reporter_status",
            "comments",
            "activities",
            "incident_updates",
            "attachments",
            "sub_issues",
            "declared_at",
            "acknowledged_at",
            "resolved_at",
            "time_to_acknowledge",
            "time_to_resolve",
            "has_published_workbook",
        )

    def get_comments(self, issue):
        """Internal comments are filtered out for anyone who is not staff."""
        from workspace.permissions import visible_comments

        request = self.context.get("request")
        user = request.user if request else None
        queryset = visible_comments(user, issue)
        return CommentSerializer(queryset, many=True).data

    def get_sub_issues(self, issue):
        return list(issue.sub_issues.values_list("identifier", flat=True))

    def get_time_to_acknowledge(self, issue):
        value = issue.time_to_acknowledge
        return round(value.total_seconds() / 60, 1) if value else None

    def get_time_to_resolve(self, issue):
        value = issue.time_to_resolve
        return round(value.total_seconds() / 60, 1) if value else None

    def get_has_published_workbook(self, issue):
        workbook = getattr(issue, "workbook", None)
        return bool(workbook and workbook.is_published)


class IssueCreateSerializer(serializers.Serializer):
    """Raising an issue. Status and priority are decided by the service layer."""

    app = serializers.CharField(write_only=True, help_text="App key, e.g. CHK")
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True)
    type = serializers.ChoiceField(choices=Issue.TYPE_CHOICES, default=Issue.BUG)
    affected_url = serializers.CharField(required=False, allow_blank=True)

    def validate_app(self, value):
        """Turn the App key into the App itself, or reject it."""
        from workspace.models import App

        app = App.objects.filter(key__iexact=value).first()
        if app is None:
            raise serializers.ValidationError(f"No App with key '{value}'.")
        return app


class IssueUpdateSerializer(serializers.Serializer):
    """Changing an issue. Every field is optional."""

    status = serializers.ChoiceField(choices=Issue.STATUS_CHOICES, required=False)
    priority = serializers.ChoiceField(choices=Issue.PRIORITY_CHOICES, required=False)
    assignee = serializers.EmailField(required=False, allow_null=True)
    severity = serializers.ChoiceField(
        choices=Issue.SEVERITY_CHOICES, required=False, allow_null=True
    )
    due_date = serializers.DateField(required=False, allow_null=True)
    labels = serializers.ListField(
        child=serializers.CharField(), required=False
    )

    def resolve(self, issue):
        """Turn emails and label names into the objects the service expects."""
        from django.contrib.auth import get_user_model

        data = dict(self.validated_data)
        if "assignee" in data:
            email = data.pop("assignee")
            data["assignee"] = (
                get_user_model().objects.filter(email=email).first()
                if email
                else None
            )
        if "labels" in data:
            data["labels"] = list(
                Label.objects.filter(app=issue.app, name__in=data["labels"])
            )
        return data
