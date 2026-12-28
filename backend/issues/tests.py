"""Tests for attachments, mentions, incidents and live updates."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import Notification, User
from knowledge.models import Workbook
from workspace.models import App, Membership

from . import services
from .models import Comment, Issue


def make_world():
    """One App with a maintainer, a developer, a reporter and an outsider."""
    app = App.objects.create(key="CHK", name="Chakra", slug="chakra")

    people = {}
    for handle, role in (
        ("maintainer", Membership.MAINTAINER),
        ("developer", Membership.DEVELOPER),
        ("reporter", Membership.REPORTER),
    ):
        user = User.objects.create_user(
            email=f"{handle}@iitr.ac.in", password="a-good-password", name=handle
        )
        Membership.objects.create(user=user, app=app, role=role)
        people[handle] = user

    people["outsider"] = User.objects.create_user(
        email="outsider@iitr.ac.in", password="a-good-password", name="outsider"
    )
    return app, people


class AttachmentUploadTests(TestCase):
    def setUp(self):
        self.app, self.people = make_world()
        self.issue = services.create_issue(
            self.people["reporter"], self.app, "The page is blank"
        )

    def _url(self):
        return reverse("issue-attachments", args=[self.issue.identifier])

    def test_the_reporter_can_attach_a_screenshot(self):
        self.client.force_login(self.people["reporter"])
        upload = SimpleUploadedFile("screenshot.png", b"not-really-a-png", "image/png")

        response = self.client.post(self._url(), {"file": upload})

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.issue.attachments.count(), 1)

    def test_a_dangerous_file_type_is_refused(self):
        self.client.force_login(self.people["reporter"])
        upload = SimpleUploadedFile("payload.exe", b"MZ", "application/octet-stream")

        response = self.client.post(self._url(), {"file": upload})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.issue.attachments.count(), 0)

    def test_an_oversized_file_is_refused(self):
        self.client.force_login(self.people["reporter"])
        too_big = SimpleUploadedFile(
            "huge.pdf", b"x" * (11 * 1024 * 1024), "application/pdf"
        )

        response = self.client.post(self._url(), {"file": too_big})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.issue.attachments.count(), 0)

    def test_somebody_outside_the_app_cannot_attach_anything(self):
        self.client.force_login(self.people["outsider"])
        upload = SimpleUploadedFile("screenshot.png", b"data", "image/png")

        response = self.client.post(self._url(), {"file": upload})

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.issue.attachments.count(), 0)

    def test_a_reporter_cannot_mark_a_file_sensitive(self):
        """Only IMG members may set the flag that hides a file from MCP."""
        self.client.force_login(self.people["reporter"])
        upload = SimpleUploadedFile("notes.pdf", b"data", "application/pdf")

        self.client.post(self._url(), {"file": upload, "is_sensitive": "true"})

        self.assertFalse(self.issue.attachments.get().is_sensitive)


class MentionTests(TestCase):
    def setUp(self):
        self.app, self.people = make_world()
        self.issue = services.create_issue(
            self.people["reporter"], self.app, "Broken link"
        )

    def _mentions_for(self, user):
        return Notification.objects.filter(
            user=user, kind=Notification.MENTIONED
        ).count()

    def test_mentioning_a_member_notifies_them(self):
        services.add_comment(
            self.people["maintainer"],
            self.issue,
            "Can you look at this @developer@iitr.ac.in",
        )
        self.assertEqual(self._mentions_for(self.people["developer"]), 1)

    def test_mentioning_somebody_outside_the_app_notifies_nobody(self):
        services.add_comment(
            self.people["maintainer"],
            self.issue,
            "Hello @outsider@iitr.ac.in",
        )
        self.assertEqual(self._mentions_for(self.people["outsider"]), 0)

    def test_an_internal_comment_does_not_notify_a_reporter(self):
        """A reporter cannot read internal notes, so must not be told about one."""
        services.add_comment(
            self.people["maintainer"],
            self.issue,
            "Ignore this one @reporter@iitr.ac.in",
            visibility=Comment.INTERNAL,
        )
        self.assertEqual(self._mentions_for(self.people["reporter"]), 0)

    def test_mentioning_yourself_notifies_nobody(self):
        services.add_comment(
            self.people["developer"],
            self.issue,
            "Note to self @developer@iitr.ac.in",
        )
        self.assertEqual(self._mentions_for(self.people["developer"]), 0)


class IncidentTests(TestCase):
    def setUp(self):
        self.app, self.people = make_world()
        self.issue = services.create_issue(
            self.people["reporter"], self.app, "Site is down"
        )
        services.declare_incident(self.people["maintainer"], self.issue)

    def test_an_unacknowledged_incident_escalates_to_maintainers(self):
        from .tasks import escalate_incident

        escalate_incident(self.issue.id)

        escalated = Notification.objects.filter(
            user=self.people["maintainer"],
            issue=self.issue,
            kind=Notification.ESCALATED,
        )
        self.assertTrue(escalated.exists())

    def test_an_acknowledged_incident_does_not_escalate(self):
        from .tasks import escalate_incident

        services.acknowledge_incident(self.people["developer"], self.issue)
        Notification.objects.all().delete()

        result = escalate_incident(self.issue.id)

        self.assertIn("already acknowledged", result)
        self.assertEqual(Notification.objects.count(), 0)

    def test_an_incident_cannot_be_closed_without_a_published_workbook(self):
        from rest_framework.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            services.update_issue(
                self.people["developer"], self.issue, status=Issue.DONE
            )

    def test_an_incident_closes_once_a_workbook_is_published(self):
        Workbook.objects.create(
            issue=self.issue,
            author=self.people["developer"],
            summary="Restarted the server",
            is_published=True,
        )
        issue = services.update_issue(
            self.people["developer"], self.issue, status=Issue.DONE
        )
        self.assertEqual(issue.status, Issue.DONE)


class NotificationEmailTests(TestCase):
    """Emails are queued only once the change is committed."""

    def setUp(self):
        from config.celery import app as celery_app

        self.celery_app = celery_app
        self.was_eager = celery_app.conf.task_always_eager
        celery_app.conf.task_always_eager = True

    def tearDown(self):
        self.celery_app.conf.task_always_eager = self.was_eager

    def test_an_email_is_queued_only_after_the_change_is_saved(self):
        from django.core import mail

        app, people = make_world()
        issue = services.create_issue(people["reporter"], app, "Typo on the page")
        mail.outbox.clear()

        with self.captureOnCommitCallbacks(execute=True):
            services.update_issue(
                people["maintainer"], issue, assignee=people["developer"]
            )

        recipients = [address for message in mail.outbox for address in message.to]
        self.assertIn("developer@iitr.ac.in", recipients)
