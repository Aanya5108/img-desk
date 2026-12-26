"""Who can see and do what, decided per App rather than globally.

A role belongs to the pair (user, App). The helpers here are the only
place that decision is made, so the REST API, the MCP server and the
background tasks all answer the question the same way.
"""

from django.db.models import Q
from rest_framework.permissions import BasePermission

from .models import App, Membership


def role_on(user, app):
    """Return the user's role on an App, or None if they are not a member."""
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return Membership.ADMIN
    membership = Membership.objects.filter(user=user, app=app).first()
    return membership.role if membership else None


def is_member(user, app):
    return role_on(user, app) is not None


def is_staff_member(user, app):
    """True for Admin, App Maintainer and Developer.

    These are the roles that work on issues, as opposed to raising them.
    """
    return role_on(user, app) in Membership.STAFF_ROLES


def is_maintainer(user, app):
    return role_on(user, app) in (Membership.ADMIN, Membership.MAINTAINER)


def member_apps(user):
    """The Apps this user belongs to."""
    if not user or not user.is_authenticated:
        return App.objects.none()
    if user.is_superuser:
        return App.objects.all()
    return App.objects.filter(memberships__user=user).distinct()


def staff_apps(user):
    """The Apps where this user may work on issues, not only raise them."""
    if not user or not user.is_authenticated:
        return App.objects.none()
    if user.is_superuser:
        return App.objects.all()
    return App.objects.filter(
        memberships__user=user, memberships__role__in=Membership.STAFF_ROLES
    ).distinct()


def visible_issues(user, queryset=None):
    """Filter issues down to what this user is allowed to see.

    Filtering happens inside the database query rather than after
    fetching, so rows the user is not entitled to never leave the
    server. A leak in a list endpoint is the easiest mistake to make
    and the hardest to notice.
    """
    from issues.models import Issue

    if queryset is None:
        queryset = Issue.objects.all()
    if not user or not user.is_authenticated:
        return queryset.none()
    if user.is_superuser:
        return queryset

    # Staff on an App see everything in it. Everyone else sees only the
    # issues they raised, and only on Apps they belong to.
    return (
        queryset.filter(app__in=member_apps(user))
        .filter(Q(app__in=staff_apps(user)) | Q(reporter=user))
        .distinct()
    )


def visible_comments(user, issue, queryset=None):
    """Internal comments are never returned to a non-staff user."""
    from issues.models import Comment

    if queryset is None:
        queryset = Comment.objects.filter(issue=issue)
    if user and user.is_authenticated and is_staff_member(user, issue.app):
        return queryset
    return queryset.filter(visibility=Comment.PUBLIC)


class IsAppMember(BasePermission):
    """Object-level check: the user belongs to the object's App."""

    def has_object_permission(self, request, view, obj):
        app = getattr(obj, "app", None)
        if app is None and hasattr(obj, "issue"):
            app = obj.issue.app
        return app is not None and is_member(request.user, app)


class IsAppStaff(BasePermission):
    """Object-level check: the user works on issues for the object's App."""

    def has_object_permission(self, request, view, obj):
        app = getattr(obj, "app", None)
        if app is None and hasattr(obj, "issue"):
            app = obj.issue.app
        return app is not None and is_staff_member(request.user, app)
