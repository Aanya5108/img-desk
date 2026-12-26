"""The MCP server: twelve tools and one prompt.

Every tool calls the same service layer the REST API calls, so a change
made by an AI assistant goes through exactly the same permission checks
and side effects as one made by clicking in the browser. No business
rule is written twice.

The server runs inside the Django process and is mounted at /mcp.
"""

from asgiref.sync import sync_to_async
from mcp.server.fastmcp import FastMCP

from .auth import current_user, require_write

mcp = FastMCP(
    "IMG Desk",
    instructions=(
        "Issue tracking and incident response for the systems maintained by "
        "the Information Management Group, IIT Roorkee. Search past workbooks "
        "before proposing a fix: most failures have happened before."
    ),
    streamable_http_path="/",
    stateless_http=True,
    json_response=True,
)


async def run(fn, *args, **kwargs):
    """Run a database function from async code.

    Django's ORM is synchronous, so it has to happen on a worker thread.
    """
    return await sync_to_async(fn, thread_sensitive=True)(*args, **kwargs)


# ============================================================ read tools


@mcp.tool()
async def list_apps() -> list[dict]:
    """List the Apps you belong to, with your role and open issue count."""

    def work():
        from issues.models import Issue
        from workspace.permissions import member_apps, role_on

        user = current_user()
        return [
            {
                "key": app.key,
                "name": app.name,
                "your_role": role_on(user, app),
                "open_issues": app.issues.exclude(
                    status__in=(Issue.DONE, Issue.CANCELLED)
                ).count(),
            }
            for app in member_apps(user)
        ]

    return await run(work)


@mcp.tool()
async def list_labels(app: str) -> list[str]:
    """List the labels defined for an App.

    Args:
        app: App key, for example CHK.
    """

    def work():
        from workspace.models import Label
        from workspace.permissions import member_apps

        return list(
            Label.objects.filter(
                app__key__iexact=app, app__in=member_apps(current_user())
            ).values_list("name", flat=True)
        )

    return await run(work)


@mcp.tool()
async def list_issues(
    app: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    label: str | None = None,
    assignee: str | None = None,
    limit: int = 25,
) -> list[dict]:
    """List issues you are allowed to see, with optional filters.

    Args:
        app: App key, for example CHK.
        status: triage, backlog, todo, in_progress, in_review, done, cancelled.
        priority: urgent, high, medium, low, none.
        label: Label name.
        assignee: Email address of the assignee.
        limit: Maximum number of issues to return.
    """

    def work():
        from issues.models import Issue
        from workspace.permissions import visible_issues

        queryset = visible_issues(
            current_user(), Issue.objects.select_related("app", "assignee")
        )
        if app:
            queryset = queryset.filter(app__key__iexact=app)
        if status:
            queryset = queryset.filter(status=status)
        if priority:
            queryset = queryset.filter(priority=priority)
        if label:
            queryset = queryset.filter(labels__name=label)
        if assignee:
            queryset = queryset.filter(assignee__email=assignee)
        return [_issue_row(issue) for issue in queryset.distinct()[:limit]]

    return await run(work)


@mcp.tool()
async def my_issues(limit: int = 25) -> list[dict]:
    """Issues assigned to you, most urgent first.

    Args:
        limit: Maximum number of issues to return.
    """

    def work():
        from issues.models import Issue
        from workspace.permissions import visible_issues

        order = {
            Issue.URGENT: 0, Issue.HIGH: 1, Issue.MEDIUM: 2,
            Issue.LOW: 3, Issue.NONE: 4,
        }
        user = current_user()
        issues = visible_issues(user).filter(assignee=user)
        issues = sorted(issues, key=lambda i: (order.get(i.priority, 9), i.created_at))
        return [_issue_row(issue) for issue in issues[:limit]]

    return await run(work)


@mcp.tool()
async def get_issue(issue_id: str) -> dict:
    """Read one issue in full: fields, comments, activity log and workbook.

    Args:
        issue_id: The issue identifier, for example CHK-142.
    """

    def work():
        issue = _get(issue_id)
        from workspace.permissions import visible_comments

        workbook = getattr(issue, "workbook", None)
        return {
            **_issue_row(issue),
            "description": issue.description,
            "affected_url": issue.affected_url,
            "reporter": issue.reporter.email,
            "reporter_sees": issue.reporter_status,
            "comments": [
                {
                    "author": comment.author.email,
                    "visibility": comment.visibility,
                    "body": comment.body,
                    "at": comment.created_at.isoformat(),
                }
                for comment in visible_comments(current_user(), issue)
            ],
            "activity": [
                {
                    "at": entry.created_at.isoformat(),
                    "actor": entry.actor.email if entry.actor else None,
                    "verb": entry.verb,
                    "field": entry.field_name,
                    "from": entry.old_value,
                    "to": entry.new_value,
                }
                for entry in issue.activities.all()
            ],
            "incident_timeline": [
                {
                    "at": update.created_at.isoformat(),
                    "state": update.state,
                    "body": update.body,
                }
                for update in issue.incident_updates.all()
            ],
            "workbook": (
                {
                    "published": workbook.is_published,
                    "summary": workbook.summary,
                    "root_cause": workbook.root_cause,
                    "fix": workbook.fix,
                }
                if workbook
                else None
            ),
            "attachments": [
                {
                    "name": attachment.original_name or str(attachment.file),
                    "sensitive": attachment.is_sensitive,
                }
                for attachment in issue.attachments.all()
            ],
        }

    return await run(work)


@mcp.tool()
async def search_workbooks(
    query: str, app: str | None = None, limit: int = 10
) -> list[dict]:
    """Search published workbooks and runbook sections for past failures.

    Use this before proposing a fix. Most problems have happened before,
    and the workbook says what the root cause turned out to be.

    Args:
        query: What to search for, in plain words.
        app: Restrict to one App key.
        limit: Maximum number of results.
    """

    def work():
        from knowledge.services import search_workbooks as search

        return search(current_user(), query, app=_app_or_none(app), limit=limit)

    return await run(work)


@mcp.tool()
async def get_runbook(app: str, topic: str | None = None) -> dict:
    """Read an App's runbook, or one topic from it.

    Search returns fragments. This returns the App's guide in full, which
    is what you want when setting something up rather than fixing it.

    Args:
        app: App key, for example CHK.
        topic: Deployment, Database, Auth, Common Errors, and so on.
    """

    def work():
        from knowledge.services import get_runbook as fetch
        from workspace.models import App

        instance = App.objects.filter(key__iexact=app).first()
        if instance is None:
            return {"error": f"No App with key '{app}'."}
        return fetch(current_user(), instance, topic=topic)

    return await run(work)


@mcp.tool()
async def search_docs(
    query: str, app: str | None = None, limit: int = 10
) -> list[dict]:
    """Search documentation, returning the matching section not the whole file.

    Documents are split at their Markdown headings and indexed section by
    section, so a result is small enough to read in full.

    Args:
        query: What to search for, in plain words.
        app: Restrict to one App key.
        limit: Maximum number of results.
    """

    def work():
        from knowledge.services import search_docs as search

        return search(current_user(), query, app=_app_or_none(app), limit=limit)

    return await run(work)


# =========================================================== write tools


@mcp.tool()
async def add_comment(
    issue_id: str, body: str, visibility: str = "public"
) -> dict:
    """Post a comment on an issue.

    Args:
        issue_id: The issue identifier, for example CHK-142.
        body: The comment text. Markdown is supported.
        visibility: "public" for the reporter to see, or "internal" for IMG only.
    """

    def work():
        from issues import services

        require_write()
        comment = services.add_comment(
            current_user(), _get(issue_id), body, visibility=visibility
        )
        return {
            "id": comment.id,
            "issue": issue_id,
            "visibility": comment.visibility,
            "created_at": comment.created_at.isoformat(),
        }

    return await run(work)


@mcp.tool()
async def update_issue(
    issue_id: str,
    status: str | None = None,
    priority: str | None = None,
    assignee: str | None = None,
    labels: list[str] | None = None,
) -> dict:
    """Change an issue's status, priority, assignee or labels.

    An incident cannot be moved to "done" until a published workbook is
    linked to it. That rule lives in the service layer, so it applies here
    exactly as it does in the web app.

    Args:
        issue_id: The issue identifier, for example CHK-142.
        status: triage, backlog, todo, in_progress, in_review, done, cancelled.
        priority: urgent, high, medium, low, none.
        assignee: Email address of the person to assign it to.
        labels: Replaces the current labels with this list of names.
    """

    def work():
        from django.contrib.auth import get_user_model
        from issues import services
        from workspace.models import Label

        require_write()
        issue = _get(issue_id)
        changes = {}
        if status is not None:
            changes["status"] = status
        if priority is not None:
            changes["priority"] = priority
        if assignee is not None:
            changes["assignee"] = (
                get_user_model().objects.filter(email=assignee).first()
            )
        if labels is not None:
            changes["labels"] = list(
                Label.objects.filter(app=issue.app, name__in=labels)
            )

        issue = services.update_issue(current_user(), issue, **changes)
        return {
            **_issue_row(issue),
            "activity_added": [
                {"verb": entry.verb, "field": entry.field_name, "to": entry.new_value}
                for entry in issue.activities.order_by("-created_at")[:5]
            ],
        }

    return await run(work)


@mcp.tool()
async def link_commit(issue_id: str, url: str, kind: str = "commit") -> dict:
    """Attach a commit or pull request link to an issue.

    Args:
        issue_id: The issue identifier, for example CHK-142.
        url: The commit or pull request URL.
        kind: "commit" or "pr".
    """

    def work():
        from issues import services

        require_write()
        issue = services.link_commit(current_user(), _get(issue_id), url, kind=kind)
        workbook = getattr(issue, "workbook", None)
        return {
            "issue": issue.identifier,
            "links": workbook.links if workbook else url,
        }

    return await run(work)


@mcp.tool()
async def draft_workbook(
    issue_id: str,
    summary: str | None = None,
    symptoms: str | None = None,
    root_cause: str | None = None,
    affected_components: str | None = None,
    steps_taken: str | None = None,
    fix: str | None = None,
    verification: str | None = None,
    prevention: str | None = None,
    links: str | None = None,
) -> dict:
    """Write a draft workbook for an issue. It is never published from here.

    You propose; a person decides what becomes part of the App's permanent
    knowledge. The draft is visible to the author and the App's Maintainers,
    who publish it from the web app.

    Args:
        issue_id: The issue identifier, for example CHK-142.
        summary: One or two lines saying what this was.
        symptoms: What the user actually saw.
        root_cause: Why it broke.
        affected_components: Which services or files were involved.
        steps_taken: What was tried, including the commands run.
        fix: What finally resolved it.
        verification: How it was confirmed fixed.
        prevention: What would stop it recurring.
        links: Commits, pull requests, log locations.
    """

    def work():
        from knowledge.services import draft_workbook as draft

        require_write()
        fields = {
            "summary": summary,
            "symptoms": symptoms,
            "root_cause": root_cause,
            "affected_components": affected_components,
            "steps_taken": steps_taken,
            "fix": fix,
            "verification": verification,
            "prevention": prevention,
            "links": links,
        }
        workbook = draft(
            current_user(), _get(issue_id),
            **{k: v for k, v in fields.items() if v is not None},
        )
        return {
            "issue": issue_id,
            "published": workbook.is_published,
            "note": "Draft saved. A Maintainer publishes it from the web app.",
        }

    return await run(work)


# ================================================================ prompt


@mcp.prompt()
def fix_issue(issue_id: str) -> str:
    """Work through an IMG Desk issue from start to finish."""
    return (
        f"Work on IMG Desk issue {issue_id}.\n\n"
        f"1. Call get_issue('{issue_id}') and read the description, the "
        f"comments and the activity log.\n"
        f"2. Call search_workbooks with words from the symptoms. Most "
        f"failures here have happened before, and the workbook will say "
        f"what the root cause turned out to be.\n"
        f"3. Call search_docs for anything you need about how this App is "
        f"set up or deployed.\n"
        f"4. Propose a fix, and say which past workbook or document it is "
        f"based on.\n"
        f"5. Once the fix is confirmed working, call draft_workbook with "
        f"the summary, symptoms, root cause, steps taken, the fix and how "
        f"you verified it. Leave it as a draft for a person to review.\n"
    )


# =============================================================== helpers


def _issue_row(issue):
    return {
        "identifier": issue.identifier,
        "app": issue.app.key,
        "title": issue.title,
        "type": issue.type,
        "status": issue.status,
        "priority": issue.priority,
        "assignee": issue.assignee.email if issue.assignee else None,
        "is_incident": issue.is_incident,
        "severity": issue.severity,
        "updated_at": issue.updated_at.isoformat(),
    }


def _get(issue_id):
    """Fetch an issue the caller is allowed to see, or raise."""
    from issues.models import Issue
    from workspace.permissions import visible_issues

    issue = visible_issues(current_user(), Issue.objects.all()).filter(
        identifier__iexact=issue_id
    ).first()
    if issue is None:
        raise ValueError(f"No issue '{issue_id}', or you cannot see it.")
    return issue


def _app_or_none(key):
    if not key:
        return None
    from workspace.models import App

    return App.objects.filter(key__iexact=key).first()
