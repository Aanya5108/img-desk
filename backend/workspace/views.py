from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import App, Label
from .permissions import member_apps, role_on
from .serializers import AppSerializer, LabelSerializer


class AppViewSet(viewsets.ReadOnlyModelViewSet):
    """The Apps the caller belongs to."""

    serializer_class = AppSerializer
    lookup_field = "key"

    def get_queryset(self):
        return member_apps(self.request.user)

    @action(detail=True, methods=["get"])
    def labels(self, request, key=None):
        app = self.get_object()
        return Response(LabelSerializer(app.labels.all(), many=True).data)

    @action(detail=True, methods=["get"])
    def members(self, request, key=None):
        app = self.get_object()
        from .serializers import MembershipSerializer

        return Response(
            MembershipSerializer(app.memberships.select_related("user"), many=True).data
        )


class LabelViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = LabelSerializer

    def get_queryset(self):
        queryset = Label.objects.filter(app__in=member_apps(self.request.user))
        app_key = self.request.query_params.get("app")
        if app_key:
            queryset = queryset.filter(app__key__iexact=app_key)
        return queryset
