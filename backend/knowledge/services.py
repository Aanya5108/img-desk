"""Rules for workbooks, runbooks and documentation search.

Search uses PostgreSQL full-text search. Matches in the summary and root
cause are weighted above matches in the steps taken, because when
someone searches for a failure they are looking for what it was, not
for a command that happened to appear in a transcript.
"""

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from workspace.permissions import is_maintainer, is_staff_member, member_apps

from .models import DocSection, Document, Runbook, RunbookSection, Workbook

WORKBOOK_VECTOR = (
    SearchVector("summary", weight="A")
    + SearchVector("root_cause", weight="A")
    + SearchVector("symptoms", weight="B")
    + SearchVector("fix", weight="B")
    + SearchVector("steps_taken", weight="C")
)
SECTION_VECTOR = SearchVector("heading", weight="A") + SearchVector("body", weight="B")
DOC_VECTOR = SearchVector("heading_path", weight="A") + SearchVector("body", weight="B")


# ----------------------------------------------------------------- search


def search_workbooks(user, query, app=None, limit=10):
    """Published workbooks and runbook sections matching a query."""
    apps = member_apps(user)
    if app is not None:
        apps = apps.filter(pk=app.pk)

    search = SearchQuery(query, search_type="websearch")

    workbooks = (
        Workbook.objects.filter(is_published=True, issue__app__in=apps)
        .annotate(rank=SearchRank("search_vector", search))
        .filter(rank__gt=0)
        .select_related("issue", "issue__app")
        .order_by("-rank")[:limit]
    )
    sections = (
        RunbookSection.objects.filter(runbook__app__in=apps)
        .annotate(rank=SearchRank("search_vector", search))
        .filter(rank__gt=0)
        .select_related("runbook", "runbook__app")
        .order_by("-rank")[:limit]
    )

    results = []
    for workbook in workbooks:
        results.append(
            {
                "kind": "workbook",
                "app": workbook.issue.app.key,
                "issue": workbook.issue.identifier,
                "title": workbook.summary[:120],
                "excerpt": workbook.root_cause[:400],
                "score": round(workbook.rank, 4),
            }
        )
    for section in sections:
        results.append(
            {
                "kind": "runbook_section",
                "app": section.runbook.app.key,
                "topic": section.topic,
                "title": section.heading,
                "excerpt": section.body[:400],
                "score": round(section.rank, 4),
            }
        )
    results.sort(key=lambda row: row["score"], reverse=True)
    return results[:limit]


def search_docs(user, query, app=None, limit=10):
    """Documentation sections matching a query.

    Documents are split at their Markdown headings and each section is
    indexed separately, so a search returns the deployment section of a
    README rather than the whole file.
    """
    apps = member_apps(user)
    if app is not None:
        apps = apps.filter(pk=app.pk)

    search = SearchQuery(query, search_type="websearch")
    sections = (
        DocSection.objects.filter(document__app__in=apps, document__is_stale=False)
        .annotate(rank=SearchRank("search_vector", search))
        .filter(rank__gt=0)
        .select_related("document", "document__app")
        .order_by("-rank")[:limit]
    )
    return [
        {
            "app": section.document.app.key,
            "heading_path": section.heading_path,
            "source_file": section.document.path or section.document.title,
            "body": section.body,
            "score": round(section.rank, 4),
        }
        for section in sections
    ]


def get_runbook(user, app, topic=None):
    """The whole runbook for an App, or one topic from it.

    search_workbooks only finds fragments. This is how an assistant reads
    an App's guide from start to finish.
    """
    if app not in member_apps(user):
        raise PermissionDenied("You are not a member of this App.")

    runbook = Runbook.objects.filter(app=app).first()
    if runbook is None:
        return {"app": app.key, "title": None, "sections": []}

    sections = runbook.sections.all()
    if topic:
        sections = sections.filter(topic__iexact=topic)

    return {
        "app": app.key,
        "title": runbook.title,
        "updated_at": runbook.updated_at,
        "sections": [
            {
                "topic": section.topic,
                "heading": section.heading,
                "body": section.body,
                "from_workbook": (
                    section.workbook.issue.identifier if section.workbook else None
                ),
            }
            for section in sections
        ],
    }


# -------------------------------------------------------------- workbooks

WORKBOOK_FIELDS = (
    "summary",
    "symptoms",
    "root_cause",
    "affected_components",
    "steps_taken",
    "fix",
    "verification",
    "prevention",
    "links",
)


@transaction.atomic
def draft_workbook(actor, issue, **fields):
    """Create or update a workbook, always leaving it unpublished.

    The assistant proposes; a person decides what becomes part of the
    App's knowledge. This is why there is no publish flag here.
    """
    if not is_staff_member(actor, issue.app):
        raise PermissionDenied("Only App members working on issues can do this.")

    workbook, _ = Workbook.objects.get_or_create(
        issue=issue, defaults={"author": actor}
    )
    if workbook.is_published:
        raise ValidationError(
            "This workbook is already published. Edit it in the web app instead."
        )

    for field in WORKBOOK_FIELDS:
        if field in fields and fields[field] is not None:
            setattr(workbook, field, fields[field])
    workbook.save()
    _reindex_workbook(workbook)
    return workbook


@transaction.atomic
def publish_workbook(actor, workbook):
    if not is_staff_member(actor, workbook.issue.app):
        raise PermissionDenied("Only App members working on issues can do this.")
    if not workbook.summary or not workbook.root_cause:
        raise ValidationError(
            "A workbook needs at least a summary and a root cause before "
            "it can be published."
        )
    workbook.is_published = True
    workbook.published_at = timezone.now()
    workbook.save(update_fields=["is_published", "published_at"])
    _reindex_workbook(workbook)
    return workbook


@transaction.atomic
def promote_to_runbook(actor, workbook, topic, heading=None, body=None):
    """A Maintainer moves a workbook into the App's permanent guide.

    A link back to the workbook is kept, so the origin of a piece of
    advice stays traceable.
    """
    app = workbook.issue.app
    if not is_maintainer(actor, app):
        raise PermissionDenied("Only a Maintainer can promote to the runbook.")
    if not workbook.is_published:
        raise ValidationError("Only a published workbook can be promoted.")

    runbook, _ = Runbook.objects.get_or_create(
        app=app, defaults={"title": f"{app.name} Runbook"}
    )
    section = RunbookSection.objects.create(
        runbook=runbook,
        workbook=workbook,
        topic=topic,
        heading=heading or workbook.summary[:200],
        body=body or f"{workbook.fix}\n\n{workbook.steps_taken}",
        position=runbook.sections.filter(topic=topic).count() + 1,
    )
    RunbookSection.objects.filter(pk=section.pk).update(search_vector=SECTION_VECTOR)
    return section


def _reindex_workbook(workbook):
    Workbook.objects.filter(pk=workbook.pk).update(search_vector=WORKBOOK_VECTOR)


def reindex_document(document):
    """Rebuild the search index for one document's sections."""
    DocSection.objects.filter(document=document).update(search_vector=DOC_VECTOR)


def split_markdown_into_sections(document: Document):
    """Split a Markdown document at its headings and store the sections.

    Each section is indexed on its own, which is what keeps a search
    result small enough to hand to an AI assistant.
    """
    lines = (document.body or "").splitlines()
    sections = []
    heading_stack = [document.path or document.title]
    current_heading = " > ".join(heading_stack)
    buffer = []

    for line in lines:
        if line.startswith("#"):
            if buffer:
                sections.append((current_heading, "\n".join(buffer).strip()))
                buffer = []
            level = len(line) - len(line.lstrip("#"))
            title = line.lstrip("#").strip()
            heading_stack = heading_stack[:level] + [title]
            current_heading = " > ".join(
                [document.path or document.title] + heading_stack[1:]
            )
        else:
            buffer.append(line)

    if buffer:
        sections.append((current_heading, "\n".join(buffer).strip()))

    document.sections.all().delete()
    for position, (heading_path, body) in enumerate(sections):
        if not body:
            continue
        DocSection.objects.create(
            document=document,
            heading_path=heading_path,
            body=body,
            position=position,
        )
    reindex_document(document)
    return document.sections.count()
