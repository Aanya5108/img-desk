import hashlib
import secrets

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Creates users identified by email instead of username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """A person who uses IMG Desk, from either login route."""

    username = None
    first_name = None
    last_name = None

    email = models.EmailField(unique=True)
    name = models.CharField(max_length=150, blank=True)
    picture = models.ImageField(upload_to="avatars/", blank=True, null=True)

    CHANNEL_I = "channel_i"
    EMAIL = "email"
    AUTH_SOURCE_CHOICES = [
        (CHANNEL_I, "Channel i"),
        (EMAIL, "Email and password"),
    ]
    auth_source = models.CharField(
        max_length=20,
        choices=AUTH_SOURCE_CHOICES,
        default=EMAIL,
        help_text="How this account was first created.",
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.email

    def get_full_name(self):
        return self.name or self.email

    def get_short_name(self):
        return self.name or self.email

    def role_on(self, app):
        """Return this user's role on an App, or None if they are not a member."""
        membership = self.memberships.filter(app=app).first()
        return membership.role if membership else None


class EmailVerification(models.Model):
    """A six digit code emailed to confirm an address at signup."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="verifications",
    )
    code = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Code for {self.user.email}"

    @property
    def is_valid(self):
        return self.used_at is None and timezone.now() < self.expires_at


class PersonalAccessToken(models.Model):
    """A token that lets an AI assistant act as this user over MCP.

    Only the hash is stored. The plain token is shown once, at creation.
    """

    READ = "read"
    WRITE = "write"
    SCOPE_CHOICES = [(READ, "Read only"), (WRITE, "Read and write")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tokens",
    )
    name = models.CharField(max_length=100, help_text="What this token is for.")
    token_hash = models.CharField(max_length=64, unique=True)
    scope = models.CharField(max_length=10, choices=SCOPE_CHOICES, default=READ)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.name} ({self.user.email})"

    @staticmethod
    def hash_token(raw_token):
        return hashlib.sha256(raw_token.encode()).hexdigest()

    @classmethod
    def issue(cls, user, name, scope=READ, expires_at=None):
        """Create a token and return (instance, plain_token)."""
        raw_token = "imgd_" + secrets.token_urlsafe(32)
        token = cls.objects.create(
            user=user,
            name=name,
            token_hash=cls.hash_token(raw_token),
            scope=scope,
            expires_at=expires_at,
        )
        return token, raw_token

    @property
    def is_active(self):
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None and timezone.now() >= self.expires_at:
            return False
        return True

    def can_write(self):
        return self.is_active and self.scope == self.WRITE


class Notification(models.Model):
    """An in-app notification. Email delivery is handled by Celery."""

    ASSIGNED = "assigned"
    MENTIONED = "mentioned"
    STATUS_CHANGED = "status_changed"
    REPLIED = "replied"
    ESCALATED = "escalated"
    KIND_CHOICES = [
        (ASSIGNED, "Assigned to you"),
        (MENTIONED, "Mentioned you"),
        (STATUS_CHANGED, "Status changed"),
        (REPLIED, "New reply"),
        (ESCALATED, "Incident escalated"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    issue = models.ForeignKey(
        "issues.Issue",
        on_delete=models.CASCADE,
        related_name="notifications",
        null=True,
        blank=True,
    )
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.get_kind_display()} for {self.user.email}"
