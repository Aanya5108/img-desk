"""Fill an empty database with believable sample data.

Run with:  python manage.py seed
Add --fresh to delete the existing sample data first.
"""

from datetime import timedelta

from django.contrib.postgres.search import SearchVector
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Notification, PersonalAccessToken, User
from issues.models import (
    Activity,
    Comment,
    IncidentUpdate,
    Issue,
    IssueRelation,
)
from knowledge.models import (
    DocSection,
    Document,
    GitRepo,
    Runbook,
    RunbookSection,
    Workbook,
)
from workspace.models import App, Label, Membership

APPS = [
    ("CHK", "Chakra", "Placement and internship portal"),
    ("CHI", "Channel i", "Institute single sign-on and student directory"),
    ("NB", "Noticeboard", "Institute notices and announcements"),
    ("WEB", "Main Website", "The public institute website"),
]

PEOPLE = [
    ("maintainer@iitr.ac.in", "R. Sharma", Membership.MAINTAINER),
    ("dev1@iitr.ac.in", "A. Kumar", Membership.DEVELOPER),
    ("dev2@iitr.ac.in", "P. Verma", Membership.DEVELOPER),
    ("viewer@iitr.ac.in", "S. Nair", Membership.VIEWER),
]

AUTHORITIES = [
    ("registrar.office@iitr.ac.in", "Registrar Office"),
    ("placement.cell@iitr.ac.in", "Placement Cell"),
]

LABELS = ["backend", "frontend", "content", "urgent-fix", "database"]

ISSUES = [
    # (app_key, type, status, priority, title, description)
    ("CHK", Issue.BUG, Issue.IN_PROGRESS, Issue.HIGH,
     "Department page shows last year's content",
     "The CSE department page still lists the 2025-26 coordinator."),
    ("CHK", Issue.BUG, Issue.TRIAGE, Issue.URGENT,
     "Login redirect loop on first sign in",
     "New users signing in through Channel i bounce between the two sites."),
    ("CHK", Issue.FEATURE_REQUEST, Issue.TODO, Issue.LOW,
     "Add bulk upload for company list",
     "Uploading 200 companies one by one before the season is slow."),
    ("CHK", Issue.CONTENT_UPDATE, Issue.DONE, Issue.MEDIUM,
     "Update eligibility criteria text",
     "Criteria changed in the senate meeting and need updating."),
    ("CHI", Issue.USER_DATA_CHANGE, Issue.IN_REVIEW, Issue.MEDIUM,
     "Correct spelling of a student's name",
     "Name recorded with a typo at admission, needs correcting on the degree."),
    ("CHI", Issue.BUG, Issue.BACKLOG, Issue.LOW,
     "Profile photo upload fails above 2 MB",
     "No error is shown, the upload silently does nothing."),
    ("NB", Issue.CONTENT_UPDATE, Issue.TODO, Issue.MEDIUM,
     "Pin the holiday notice to the top",
     "The winter break notice should stay pinned until January."),
    ("NB", Issue.BUG, Issue.CANCELLED, Issue.NONE,
     "Notices not sorted by date",
     "Reported in error, sorting is by pin status then date as designed."),
    ("WEB", Issue.BUG, Issue.TRIAGE, Issue.HIGH,
     "Broken links in the alumni section",
     "Six links in the alumni pages return 404."),
    ("WEB", Issue.FEATURE_REQUEST, Issue.BACKLOG, Issue.LOW,
     "Add a dark mode toggle",
     "Requested by several departments."),
]


class Command(BaseCommand):
    help = "Create sample Apps, users, issues, workbooks and documentation."

    def add_arguments(self, parser):
        parser.add_argument(
            "--fresh",
            action="store_true",
            help="Delete existing sample data before seeding.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options["fresh"]:
            self.stdout.write("Removing existing sample data...")
            Issue.objects.all().delete()
            App.objects.all().delete()
            User.objects.filter(is_superuser=False).delete()

        apps = self._create_apps()
        staff, authorities = self._create_people(apps)
        self._create_labels(apps)
        issues = self._create_issues(apps, staff, authorities)
        self._create_incident(apps["CHK"], staff, authorities)
        self._create_workbooks(issues, staff)
        self._create_docs(apps)
        self._create_tokens(staff)
        self._refresh_search_vectors()

        self.stdout.write(self.style.SUCCESS("\nSample data created."))
        self.stdout.write(f"  Apps:      {App.objects.count()}")
        self.stdout.write(f"  Users:     {User.objects.count()}")
        self.stdout.write(f"  Issues:    {Issue.objects.count()}")
        self.stdout.write(f"  Workbooks: {Workbook.objects.count()}")
        self.stdout.write(f"  Documents: {Document.objects.count()}")
        self.stdout.write("\nEveryone's password is: imgdesk123")

    # ------------------------------------------------------------------

    def _create_apps(self):
        apps = {}
        for key, name, description in APPS:
            app, _ = App.objects.get_or_create(
                key=key,
                defaults={
                    "name": name,
                    "slug": name.lower().replace(" ", "-"),
                    "description": description,
                },
            )
            apps[key] = app
            Runbook.objects.get_or_create(
                app=app, defaults={"title": f"{name} Runbook"}
            )
        self.stdout.write(f"Apps: {len(apps)}")
        return apps

    def _create_people(self, apps):
        staff = {}
        for email, name, role in PEOPLE:
            user, created = User.objects.get_or_create(
                email=email,
                defaults={"name": name, "auth_source": User.CHANNEL_I},
            )
            if created:
                user.set_password("imgdesk123")
                user.save()
            staff[email] = user
            for app in apps.values():
                Membership.objects.get_or_create(
                    user=user, app=app, defaults={"role": role}
                )

        authorities = {}
        for email, name in AUTHORITIES:
            user, created = User.objects.get_or_create(
                email=email, defaults={"name": name, "auth_source": User.EMAIL}
            )
            if created:
                user.set_password("imgdesk123")
                user.save()
            authorities[email] = user
            for app in apps.values():
                Membership.objects.get_or_create(
                    user=user, app=app, defaults={"role": Membership.REPORTER}
                )

        self.stdout.write(f"Users: {len(staff) + len(authorities)}")
        return staff, authorities

    def _create_labels(self, apps):
        count = 0
        for app in apps.values():
            for name in LABELS:
                _, created = Label.objects.get_or_create(app=app, name=name)
                count += int(created)
        self.stdout.write(f"Labels: {count}")

    def _create_issues(self, apps, staff, authorities):
        reporters = list(authorities.values())
        developers = [staff["dev1@iitr.ac.in"], staff["dev2@iitr.ac.in"]]
        created = []

        for index, row in enumerate(ISSUES):
            key, type_, status, priority, title, description = row
            if Issue.objects.filter(title=title, app=apps[key]).exists():
                continue

            assignee = None
            if status not in (Issue.TRIAGE, Issue.BACKLOG):
                assignee = developers[index % len(developers)]

            issue = Issue.objects.create(
                app=apps[key],
                type=type_,
                status=status,
                priority=priority,
                title=title,
                description=description,
                reporter=reporters[index % len(reporters)],
                assignee=assignee,
                affected_url=f"https://{apps[key].slug}.iitr.ac.in/",
            )
            issue.labels.add(apps[key].labels.first())

            Activity.objects.create(
                issue=issue,
                actor=issue.reporter,
                verb="created",
                new_value=Issue.TRIAGE,
            )
            if status != Issue.TRIAGE:
                Activity.objects.create(
                    issue=issue,
                    actor=staff["maintainer@iitr.ac.in"],
                    verb="changed status",
                    field_name="status",
                    old_value=Issue.TRIAGE,
                    new_value=status,
                )

            Comment.objects.create(
                issue=issue,
                author=issue.reporter,
                body="Please look into this when you get a chance.",
                visibility=Comment.PUBLIC,
            )
            if assignee:
                Comment.objects.create(
                    issue=issue,
                    author=assignee,
                    body="Reproduced on staging. Looks like a caching problem.",
                    visibility=Comment.INTERNAL,
                )
            created.append(issue)

        # One pair of related issues, so the relation table is not empty.
        if len(created) >= 2:
            IssueRelation.objects.get_or_create(
                from_issue=created[0],
                to_issue=created[3] if len(created) > 3 else created[1],
                kind=IssueRelation.RELATES_TO,
            )

        self.stdout.write(f"Issues: {len(created)}")
        return created

    def _create_incident(self, app, staff, authorities):
        title = "Chakra is down for all users"
        if Issue.objects.filter(title=title).exists():
            return None

        declared = timezone.now() - timedelta(hours=3)
        incident = Issue.objects.create(
            app=app,
            type=Issue.INCIDENT,
            status=Issue.IN_PROGRESS,
            priority=Issue.URGENT,
            title=title,
            description="Every page returns a 502 error since about 14:00.",
            reporter=list(authorities.values())[0],
            assignee=staff["dev1@iitr.ac.in"],
            is_incident=True,
            severity=Issue.SEV1,
            declared_at=declared,
            acknowledged_at=declared + timedelta(minutes=4),
            acknowledged_by=staff["dev1@iitr.ac.in"],
        )

        Activity.objects.create(
            issue=incident, actor=incident.reporter, verb="declared incident",
            new_value=Issue.SEV1,
        )
        Activity.objects.create(
            issue=incident, actor=staff["dev1@iitr.ac.in"], verb="acknowledged",
        )

        states = [
            (Issue.TRIAGE, IncidentUpdate.INVESTIGATING,
             "Looking at the load balancer logs.", 5),
            (Issue.TRIAGE, IncidentUpdate.IDENTIFIED,
             "Database connection pool is exhausted.", 25),
            (Issue.TRIAGE, IncidentUpdate.MONITORING,
             "Pool size raised and the service is responding again.", 50),
        ]
        for _, state, body, minutes in states:
            IncidentUpdate.objects.create(
                issue=incident,
                state=state,
                body=body,
                author=staff["dev1@iitr.ac.in"],
                created_at=declared + timedelta(minutes=minutes),
            )

        Notification.objects.create(
            user=staff["dev1@iitr.ac.in"],
            issue=incident,
            kind=Notification.ASSIGNED,
            message=f"{incident.identifier} was assigned to you",
        )

        self.stdout.write("Incident: 1")
        return incident

    def _create_workbooks(self, issues, staff):
        done = [i for i in issues if i.status == Issue.DONE]
        incident = Issue.objects.filter(is_incident=True).first()
        targets = done + ([incident] if incident else [])
        count = 0

        for issue in targets:
            if hasattr(issue, "workbook"):
                continue
            workbook = Workbook.objects.create(
                issue=issue,
                author=staff["dev1@iitr.ac.in"],
                summary=f"{issue.title} - resolved.",
                symptoms="Users reported the page was wrong or unreachable.",
                root_cause=(
                    "A cached template was being served after the source "
                    "content had already been updated."
                ),
                affected_components="web frontend, redis cache",
                steps_taken=(
                    "Checked the application logs, confirmed the cache key, "
                    "then cleared it:\n\n```\nredis-cli DEL page:dept:cse\n```"
                ),
                fix="Cleared the stale cache key and shortened the cache lifetime.",
                verification="Loaded the page in a private window and confirmed "
                "the new content appeared.",
                prevention="Invalidate the cache key whenever content is saved, "
                "rather than relying on expiry.",
                links="https://github.com/img/chakra/pull/418",
                is_published=True,
                published_at=timezone.now(),
            )
            count += 1

            runbook = Runbook.objects.filter(app=issue.app).first()
            if runbook:
                RunbookSection.objects.get_or_create(
                    runbook=runbook,
                    heading="Clearing a stale page cache",
                    defaults={
                        "workbook": workbook,
                        "topic": "Common Errors",
                        "body": workbook.fix + "\n\n" + workbook.steps_taken,
                        "position": 1,
                    },
                )

        self.stdout.write(f"Workbooks: {count}")

    def _create_docs(self, apps):
        count = 0
        for key, app in apps.items():
            repo, _ = GitRepo.objects.get_or_create(
                app=app,
                url=f"https://github.com/img-iitr/{app.slug}",
                defaults={"paths": "README.md, docs/"},
            )
            document, created = Document.objects.get_or_create(
                app=app,
                path="README.md",
                defaults={
                    "repo": repo,
                    "source": Document.GIT,
                    "title": f"{app.name} README",
                    "body": "Setup, deployment and troubleshooting notes.",
                    "commit_sha": "a1b2c3d",
                },
            )
            if created:
                count += 1
                sections = [
                    ("README.md > Setup",
                     "Clone the repository, copy .env.example to .env and run "
                     "docker compose up."),
                    ("README.md > Deployment",
                     "Deployments run from the main branch. Nginx serves the "
                     "built frontend and proxies /api to the backend."),
                    ("README.md > Troubleshooting",
                     "If pages serve stale content, clear the redis cache keys "
                     "prefixed with page:."),
                ]
                for position, (heading, body) in enumerate(sections):
                    DocSection.objects.create(
                        document=document,
                        heading_path=heading,
                        body=body,
                        position=position,
                    )
        self.stdout.write(f"Documents: {count}")

    def _create_tokens(self, staff):
        user = staff["dev1@iitr.ac.in"]
        if PersonalAccessToken.objects.filter(user=user).exists():
            return
        token, raw = PersonalAccessToken.issue(
            user=user, name="Claude Code on my laptop",
            scope=PersonalAccessToken.WRITE,
        )
        self.stdout.write(self.style.WARNING(f"\nMCP token for {user.email}:"))
        self.stdout.write(f"  {raw}")
        self.stdout.write("  (shown once, store it somewhere)")

    def _refresh_search_vectors(self):
        """Fill the full-text search columns so search returns results."""
        Workbook.objects.update(
            search_vector=SearchVector("summary", weight="A")
            + SearchVector("root_cause", weight="A")
            + SearchVector("symptoms", weight="B")
            + SearchVector("steps_taken", weight="C")
            + SearchVector("fix", weight="B")
        )
        RunbookSection.objects.update(
            search_vector=SearchVector("heading", weight="A")
            + SearchVector("body", weight="B")
        )
        DocSection.objects.update(
            search_vector=SearchVector("heading_path", weight="A")
            + SearchVector("body", weight="B")
        )
        self.stdout.write("Search indexes refreshed")
