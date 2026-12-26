from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from workspace.models import App
from workspace.permissions import staff_apps, visible_issues

from . import services
from .models import Comment, Issue
from .serializers import (
    CommentSerializer,
    IncidentUpdateSerializer,
    IssueCreateSerializer,
    IssueDetailSerializer,
    IssueListSerializer,
    IssueUpdateSerializer,
)


class IssueViewSet(viewsets.ModelViewSet):
    """Issues, filtered to what the caller is allowed to see.

    Lookups use the human identifier (CHK-142) rather than a database id,
    so the same string works in the UI, in the API and in the MCP tools.
    """

    lookup_field = "identifier"
    lookup_value_regex = "[A-Za-z]+-[0-9]+"
    http_method_names = ("get", "post", "patch", "head", "options")

    def get_queryset(self):
        queryset = (
            Issue.objects.select_related("app", "assignee", "reporter")
            .prefetch_related("labels", "activities", "incident_updates")
        )
        queryset = visible_issues(self.request.user, queryset)

        params = self.request.query_params
        if params.get("app"):
            queryset = queryset.filter(app__key__iexact=params["app"])
        if params.get("status"):
            queryset = queryset.filter(status__in=params["status"].split(","))
        if params.get("priority"):
            queryset = queryset.filter(priority__in=params["priority"].split(","))
        if params.get("type"):
            queryset = queryset.filter(type=params["type"])
        if params.get("label"):
            queryset = queryset.filter(labels__name=params["label"])
        if params.get("assignee"):
            queryset = queryset.filter(assignee__email=params["assignee"])
        if params.get("incidents") == "true":
            queryset = queryset.filter(is_incident=True)
        return queryset.distinct()

    def get_serializer_class(self):
        if self.action == "list":
            return IssueListSerializer
        if self.action == "create":
            return IssueCreateSerializer
        return IssueDetailSerializer

    def create(self, request, *args, **kwargs):
        serializer = IssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issue = services.create_issue(
            actor=request.user,
            app=serializer.validated_data["app"],
            title=serializer.validated_data["title"],
            description=serializer.validated_data.get("description", ""),
            type=serializer.validated_data["type"],
            affected_url=serializer.validated_data.get("affected_url", ""),
        )
        return Response(
            IssueDetailSerializer(issue, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, *args, **kwargs):
        issue = self.get_object()
        serializer = IssueUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        issue = services.update_issue(request.user, issue, **serializer.resolve(issue))
        return Response(
            IssueDetailSerializer(issue, context={"request": request}).data
        )

    # ------------------------------------------------------------ actions

    @action(detail=False, methods=["get"], url_path="mine")
    def mine(self, request):
        """Issues assigned to the caller, most urgent first."""
        order = {
            Issue.URGENT: 0, Issue.HIGH: 1, Issue.MEDIUM: 2,
            Issue.LOW: 3, Issue.NONE: 4,
        }
        issues = self.get_queryset().filter(assignee=request.user)
        issues = sorted(issues, key=lambda i: (order.get(i.priority, 9), i.created_at))
        return Response(
            IssueListSerializer(issues, many=True, context={"request": request}).data
        )

    @action(detail=False, methods=["get"], url_path="triage")
    def triage(self, request):
        """The triage inbox, for Apps where the caller is a Maintainer."""
        issues = self.get_queryset().filter(
            status=Issue.TRIAGE, app__in=staff_apps(request.user)
        )
        return Response(
            IssueListSerializer(issues, many=True, context={"request": request}).data
        )

    @action(detail=True, methods=["get", "post"], url_path="comments")
    def comments(self, request, identifier=None):
        issue = self.get_object()
        if request.method == "GET":
            from workspace.permissions import visible_comments

            queryset = visible_comments(request.user, issue)
            return Response(CommentSerializer(queryset, many=True).data)

        comment = services.add_comment(
            actor=request.user,
            issue=issue,
            body=request.data.get("body", ""),
            visibility=request.data.get("visibility", Comment.PUBLIC),
        )
        return Response(
            CommentSerializer(comment).data, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["post"])
    def accept(self, request, identifier=None):
        issue = services.accept_issue(
            actor=request.user,
            issue=self.get_object(),
            priority=request.data.get("priority"),
            assignee=_user_by_email(request.data.get("assignee")),
        )
        return Response(IssueDetailSerializer(issue, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def decline(self, request, identifier=None):
        issue = services.decline_issue(
            actor=request.user,
            issue=self.get_object(),
            reason=request.data.get("reason", "No reason given."),
        )
        return Response(IssueDetailSerializer(issue, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def merge(self, request, identifier=None):
        target = get_object_or_404(Issue, identifier=request.data.get("into"))
        issue = services.merge_issue(request.user, self.get_object(), target)
        return Response(IssueDetailSerializer(issue, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def reopen(self, request, identifier=None):
        issue = services.reopen_issue(request.user, self.get_object())
        return Response(IssueDetailSerializer(issue, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="declare-incident")
    def declare_incident(self, request, identifier=None):
        issue = services.declare_incident(
            request.user, self.get_object(),
            severity=request.data.get("severity", Issue.SEV2),
        )
        return Response(IssueDetailSerializer(issue, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, identifier=None):
        issue = services.acknowledge_incident(request.user, self.get_object())
        return Response(IssueDetailSerializer(issue, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="incident-update")
    def incident_update(self, request, identifier=None):
        update = services.post_incident_update(
            actor=request.user,
            issue=self.get_object(),
            state=request.data.get("state"),
            body=request.data.get("body", ""),
        )
        return Response(
            IncidentUpdateSerializer(update).data, status=status.HTTP_201_CREATED
        )


def _user_by_email(email):
    from django.contrib.auth import get_user_model

    if not email:
        return None
    return get_user_model().objects.filter(email=email).first()
