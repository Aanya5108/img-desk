from django.contrib import admin

from .models import (
    Activity,
    Attachment,
    Comment,
    IncidentUpdate,
    Issue,
    IssueRelation,
)


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0
    fields = ("author", "visibility", "body", "created_at")
    readonly_fields = ("created_at",)


class ActivityInline(admin.TabularInline):
    model = Activity
    extra = 0
    can_delete = False
    fields = ("created_at", "actor", "verb", "field_name", "old_value", "new_value")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        # The activity log is append-only, written by the service layer.
        return False


class AttachmentInline(admin.TabularInline):
    model = Attachment
    extra = 0


class IncidentUpdateInline(admin.TabularInline):
    model = IncidentUpdate
    extra = 0


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    list_display = (
        "identifier",
        "title",
        "app",
        "status",
        "priority",
        "assignee",
        "is_incident",
        "updated_at",
    )
    list_filter = ("app", "status", "priority", "type", "is_incident")
    search_fields = ("identifier", "title", "description")
    autocomplete_fields = ("app", "reporter", "assignee", "parent")
    filter_horizontal = ("labels",)
    readonly_fields = ("identifier", "created_at", "updated_at")
    inlines = (CommentInline, IncidentUpdateInline, AttachmentInline, ActivityInline)

    fieldsets = (
        (None, {"fields": ("identifier", "app", "title", "description", "affected_url")}),
        ("Tracking", {"fields": ("type", "status", "priority", "labels", "due_date")}),
        ("People", {"fields": ("reporter", "assignee", "parent")}),
        (
            "Incident",
            {
                "fields": (
                    "is_incident",
                    "severity",
                    "declared_at",
                    "acknowledged_at",
                    "acknowledged_by",
                    "resolved_at",
                )
            },
        ),
        ("Dates", {"fields": ("created_at", "updated_at")}),
    )


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("issue", "author", "visibility", "created_at")
    list_filter = ("visibility",)
    search_fields = ("body", "issue__identifier")


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("issue", "actor", "verb", "field_name", "created_at")
    list_filter = ("verb",)
    search_fields = ("issue__identifier",)


@admin.register(IssueRelation)
class IssueRelationAdmin(admin.ModelAdmin):
    list_display = ("from_issue", "kind", "to_issue")
    list_filter = ("kind",)


@admin.register(IncidentUpdate)
class IncidentUpdateAdmin(admin.ModelAdmin):
    list_display = ("issue", "state", "author", "created_at")
    list_filter = ("state",)


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ("issue", "original_name", "is_sensitive", "uploaded_at")
    list_filter = ("is_sensitive",)
