from rest_framework import serializers

from .models import App, Label, Membership


class LabelSerializer(serializers.ModelSerializer):
    class Meta:
        model = Label
        fields = ("id", "name", "colour")


class AppSerializer(serializers.ModelSerializer):
    my_role = serializers.SerializerMethodField()
    open_issues = serializers.SerializerMethodField()

    class Meta:
        model = App
        fields = ("id", "key", "name", "slug", "description", "my_role", "open_issues")

    def get_my_role(self, app):
        from .permissions import role_on

        request = self.context.get("request")
        return role_on(request.user, app) if request else None

    def get_open_issues(self, app):
        from issues.models import Issue

        return app.issues.exclude(
            status__in=(Issue.DONE, Issue.CANCELLED)
        ).count()


class MembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.name", read_only=True)
    app_key = serializers.CharField(source="app.key", read_only=True)

    class Meta:
        model = Membership
        fields = ("id", "user_email", "user_name", "app_key", "role")
