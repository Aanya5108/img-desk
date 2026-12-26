from django.contrib import admin

from .models import App, Label, Membership


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 1
    autocomplete_fields = ("user",)


class LabelInline(admin.TabularInline):
    model = Label
    extra = 1


@admin.register(App)
class AppAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "issue_counter", "created_at")
    search_fields = ("key", "name")
    prepopulated_fields = {"slug": ("name",)}
    inlines = (MembershipInline, LabelInline)


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "app", "role", "created_at")
    list_filter = ("role", "app")
    search_fields = ("user__email", "user__name", "app__key")
    autocomplete_fields = ("user", "app")


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    list_display = ("name", "app", "colour")
    list_filter = ("app",)
    search_fields = ("name",)
