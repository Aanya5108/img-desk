from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from issues.models import Issue
from workspace.models import App
from workspace.permissions import member_apps

from . import services
from .models import Document, Runbook, Workbook
from .serializers import (
    DocumentSerializer,
    RunbookSerializer,
    WorkbookDraftSerializer,
    WorkbookSerializer,
)


class WorkbookViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = WorkbookSerializer

    def get_queryset(self):
        return Workbook.objects.filter(
            issue__app__in=member_apps(self.request.user)
        ).select_related("issue", "issue__app", "author")

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        workbook = services.publish_workbook(request.user, self.get_object())
        return Response(WorkbookSerializer(workbook).data)

    @action(detail=True, methods=["post"])
    def promote(self, request, pk=None):
        section = services.promote_to_runbook(
            actor=request.user,
            workbook=self.get_object(),
            topic=request.data.get("topic", "General"),
            heading=request.data.get("heading"),
            body=request.data.get("body"),
        )
        return Response({"id": section.id, "heading": section.heading}, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def draft_workbook(request, identifier):
    """Create or update the draft workbook for an issue."""
    issue = get_object_or_404(Issue, identifier=identifier)
    serializer = WorkbookDraftSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    workbook = services.draft_workbook(
        request.user, issue, **serializer.validated_data
    )
    return Response(WorkbookSerializer(workbook).data, status=201)


class RunbookViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RunbookSerializer
    lookup_field = "app__key"

    def get_queryset(self):
        return Runbook.objects.filter(
            app__in=member_apps(self.request.user)
        ).prefetch_related("sections")


class DocumentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DocumentSerializer

    def get_queryset(self):
        queryset = Document.objects.filter(
            app__in=member_apps(self.request.user)
        ).prefetch_related("sections")
        app_key = self.request.query_params.get("app")
        if app_key:
            queryset = queryset.filter(app__key__iexact=app_key)
        return queryset


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_workbooks(request):
    """Full text search over published workbooks and runbook sections."""
    query = request.query_params.get("q", "").strip()
    if not query:
        return Response({"results": [], "query": ""})

    app = _app_or_none(request.query_params.get("app"))
    results = services.search_workbooks(
        request.user, query, app=app,
        limit=int(request.query_params.get("limit", 10)),
    )
    return Response({"query": query, "count": len(results), "results": results})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_docs(request):
    """Full text search over documentation, returning sections not whole files."""
    query = request.query_params.get("q", "").strip()
    if not query:
        return Response({"results": [], "query": ""})

    app = _app_or_none(request.query_params.get("app"))
    results = services.search_docs(
        request.user, query, app=app,
        limit=int(request.query_params.get("limit", 10)),
    )
    return Response({"query": query, "count": len(results), "results": results})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def runbook_for_app(request, key):
    app = get_object_or_404(App, key__iexact=key)
    return Response(
        services.get_runbook(
            request.user, app, topic=request.query_params.get("topic")
        )
    )


def _app_or_none(key):
    if not key:
        return None
    return App.objects.filter(key__iexact=key).first()
