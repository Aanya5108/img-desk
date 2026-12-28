"""Every web address IMG Desk answers on."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from accounts import registration as account_registration
from accounts import views as account_views
from issues.attachments import upload_attachment
from issues.views import IssueViewSet
from knowledge import views as knowledge_views
from workspace.views import AppViewSet, LabelViewSet

router = DefaultRouter()
router.register("issues", IssueViewSet, basename="issue")
router.register("apps", AppViewSet, basename="app")
router.register("labels", LabelViewSet, basename="label")
router.register("workbooks", knowledge_views.WorkbookViewSet, basename="workbook")
router.register("documents", knowledge_views.DocumentViewSet, basename="document")

api_patterns = [
    path("", include(router.urls)),
    path("me/", account_views.me, name="me"),
    path("auth/signup/", account_registration.signup, name="signup"),
    path("auth/verify/", account_registration.verify_email, name="verify-email"),
    path("auth/login/", account_registration.email_login, name="email-login"),
    path(
        "issues/<str:identifier>/attachments/",
        upload_attachment,
        name="issue-attachments",
    ),
    path("tokens/", account_views.tokens, name="tokens"),
    path("tokens/<int:pk>/revoke/", account_views.revoke_token, name="revoke-token"),
    path("mcp-setup/", account_views.mcp_setup, name="mcp-setup"),
    path("notifications/", account_views.notifications, name="notifications"),
    path(
        "issues/<str:identifier>/workbook/",
        knowledge_views.draft_workbook,
        name="draft-workbook",
    ),
    path("search/workbooks/", knowledge_views.search_workbooks, name="search-workbooks"),
    path("search/docs/", knowledge_views.search_docs, name="search-docs"),
    path("runbooks/<str:key>/", knowledge_views.runbook_for_app, name="runbook"),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include(api_patterns)),
    path("api-auth/", include("rest_framework.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
