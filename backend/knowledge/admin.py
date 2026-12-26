from django.contrib import admin

from .models import Document, DocSection, GitRepo, Runbook, RunbookSection, Workbook


class DocSectionInline(admin.TabularInline):
    model = DocSection
    extra = 0
    fields = ("position", "heading_path", "body")


class RunbookSectionInline(admin.TabularInline):
    model = RunbookSection
    extra = 0
    fields = ("topic", "position", "heading", "body", "workbook")
    autocomplete_fields = ("workbook",)


@admin.register(Workbook)
class WorkbookAdmin(admin.ModelAdmin):
    list_display = ("issue", "author", "is_published", "updated_at")
    list_filter = ("is_published",)
    search_fields = ("issue__identifier", "summary", "root_cause", "steps_taken")
    autocomplete_fields = ("issue",)

    fieldsets = (
        (None, {"fields": ("issue", "author", "is_published", "published_at")}),
        ("What happened", {"fields": ("summary", "symptoms", "root_cause")}),
        (
            "What was done",
            {"fields": ("affected_components", "steps_taken", "fix", "verification")},
        ),
        ("Afterwards", {"fields": ("prevention", "links")}),
    )


@admin.register(Runbook)
class RunbookAdmin(admin.ModelAdmin):
    list_display = ("title", "app", "updated_at")
    inlines = (RunbookSectionInline,)


@admin.register(RunbookSection)
class RunbookSectionAdmin(admin.ModelAdmin):
    list_display = ("heading", "topic", "runbook", "workbook")
    list_filter = ("topic",)
    search_fields = ("heading", "body")


@admin.register(GitRepo)
class GitRepoAdmin(admin.ModelAdmin):
    list_display = ("url", "app", "provider", "last_synced_at")
    list_filter = ("provider", "app")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "app", "source", "path", "is_stale", "updated_at")
    list_filter = ("app", "source", "is_stale")
    search_fields = ("title", "path", "body")
    inlines = (DocSectionInline,)


@admin.register(DocSection)
class DocSectionAdmin(admin.ModelAdmin):
    list_display = ("heading_path", "document", "position")
    search_fields = ("heading_path", "body")
