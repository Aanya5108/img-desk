"""Tests for signing up and confirming an email address."""

from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import EmailVerification, User


class SignupTests(TestCase):
    def test_signup_creates_an_unconfirmed_account_and_a_code(self):
        response = self.client.post(
            reverse("signup"),
            {"email": "office@iitr.ac.in", "password": "a-good-password", "name": "Office"},
        )
        self.assertEqual(response.status_code, 202)

        user = User.objects.get(email="office@iitr.ac.in")
        self.assertFalse(user.is_active, "a new account must start unconfirmed")
        self.assertEqual(EmailVerification.objects.filter(user=user).count(), 1)

    def test_short_password_is_refused(self):
        response = self.client.post(
            reverse("signup"), {"email": "a@iitr.ac.in", "password": "short"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email="a@iitr.ac.in").exists())

    def test_signing_up_twice_does_not_reveal_that_the_address_is_taken(self):
        User.objects.create_user(email="taken@iitr.ac.in", password="a-good-password")

        first = self.client.post(
            reverse("signup"),
            {"email": "brand-new@iitr.ac.in", "password": "a-good-password"},
        )
        second = self.client.post(
            reverse("signup"),
            {"email": "taken@iitr.ac.in", "password": "a-good-password"},
        )

        self.assertEqual(first.status_code, second.status_code)
        self.assertEqual(first.json(), second.json())

    def test_the_code_confirms_the_address(self):
        self.client.post(
            reverse("signup"),
            {"email": "office@iitr.ac.in", "password": "a-good-password"},
        )
        verification = EmailVerification.objects.get()

        response = self.client.post(
            reverse("verify-email"),
            {"email": "office@iitr.ac.in", "code": verification.code},
        )
        self.assertEqual(response.status_code, 200)

        user = User.objects.get(email="office@iitr.ac.in")
        self.assertTrue(user.is_active)
        verification.refresh_from_db()
        self.assertIsNotNone(verification.used_at, "a used code must be marked used")

    def test_a_wrong_code_is_refused(self):
        self.client.post(
            reverse("signup"),
            {"email": "office@iitr.ac.in", "password": "a-good-password"},
        )
        response = self.client.post(
            reverse("verify-email"), {"email": "office@iitr.ac.in", "code": "000000"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.get(email="office@iitr.ac.in").is_active)

    def test_an_expired_code_is_refused(self):
        self.client.post(
            reverse("signup"),
            {"email": "office@iitr.ac.in", "password": "a-good-password"},
        )
        verification = EmailVerification.objects.get()
        verification.expires_at = timezone.now() - timedelta(minutes=1)
        verification.save(update_fields=["expires_at"])

        response = self.client.post(
            reverse("verify-email"),
            {"email": "office@iitr.ac.in", "code": verification.code},
        )
        self.assertEqual(response.status_code, 400)


class LoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="office@iitr.ac.in", password="a-good-password"
        )

    def test_a_confirmed_account_can_sign_in(self):
        response = self.client.post(
            reverse("email-login"),
            {"email": "office@iitr.ac.in", "password": "a-good-password"},
        )
        self.assertEqual(response.status_code, 200)

    def test_an_unconfirmed_account_cannot_sign_in(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("email-login"),
            {"email": "office@iitr.ac.in", "password": "a-good-password"},
        )
        self.assertEqual(response.status_code, 401)

    def test_a_wrong_password_is_refused(self):
        response = self.client.post(
            reverse("email-login"),
            {"email": "office@iitr.ac.in", "password": "not-the-password"},
        )
        self.assertEqual(response.status_code, 401)


class VerificationEmailTests(TestCase):
    def test_the_code_is_actually_emailed(self):
        from .tasks import send_verification_code

        user = User.objects.create_user(
            email="office@iitr.ac.in", password="a-good-password"
        )
        verification = EmailVerification.objects.create(
            user=user,
            code="123456",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

        send_verification_code(verification.id)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("123456", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["office@iitr.ac.in"])
