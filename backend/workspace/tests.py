"""Tests for who is allowed to see what."""

from django.test import TestCase

from issues import services
from issues.tests import make_world
from workspace.permissions import visible_issues


class VisibilityTests(TestCase):
    def setUp(self):
        self.app, self.people = make_world()
        self.mine = services.create_issue(
            self.people["reporter"], self.app, "Raised by the reporter"
        )
        self.theirs = services.create_issue(
            self.people["maintainer"], self.app, "Raised by a maintainer"
        )

    def test_a_reporter_sees_only_their_own_issues(self):
        visible = visible_issues(self.people["reporter"])
        self.assertIn(self.mine, visible)
        self.assertNotIn(self.theirs, visible)

    def test_img_members_see_every_issue_on_their_app(self):
        visible = visible_issues(self.people["developer"])
        self.assertIn(self.mine, visible)
        self.assertIn(self.theirs, visible)

    def test_somebody_outside_the_app_sees_nothing(self):
        visible = visible_issues(self.people["outsider"])
        self.assertEqual(visible.count(), 0)
