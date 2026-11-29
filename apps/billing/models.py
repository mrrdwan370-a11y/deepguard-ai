from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils import timezone

from apps.core.models import TimeStampedModel


class Plan(models.TextChoices):
    FREE = "free", _("Free")
    PRO = "pro", _("Pro")
    BUSINESS = "business", _("Business")


class Subscription(TimeStampedModel):
    """The user's current plan. Payments are NOT integrated: only FREE is
    auto-activated; paid plans require an admin grant after a PlanRequest."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        PENDING = "pending", _("Pending (payment not integrated)")
        CANCELED = "canceled", _("Canceled")

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="subscription")
    plan = models.CharField(max_length=16, choices=Plan.choices, default=Plan.FREE, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    current_period_start = models.DateTimeField(default=timezone.now)

    def quotas(self):
        return settings.PLAN_QUOTAS.get(self.plan, settings.PLAN_QUOTAS["free"])

    def __str__(self):
        return f"{self.user_id} on {self.plan} ({self.status})"


class PlanRequest(TimeStampedModel):
    """A user asking for a paid plan. No payment is simulated; an admin
    reviews and grants it, which is the honest non-integrated flow."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        GRANTED = "granted", _("Granted by admin")
        DECLINED = "declined", _("Declined")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="plan_requests")
    plan = models.CharField(max_length=16, choices=Plan.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    note = models.TextField(blank=True)


class UsageCredit(TimeStampedModel):
    """Monthly usage ledger per quota kind, counted from real DB rows."""

    class Kind(models.TextChoices):
        IMAGE = "image_analyses", _("Image analyses")
        VIDEO = "video_analyses", _("Video analyses")
        AUDIO = "audio_analyses", _("Audio analyses")
        GENERATION = "generation_credits", _("Generation credits")
        REPORT = "reports", _("Reports")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="usage_credits")
    month = models.CharField(max_length=7, db_index=True)  # YYYY-MM
    kind = models.CharField(max_length=32, choices=Kind.choices, db_index=True)
    used = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("user", "month", "kind")]
        indexes = [models.Index(fields=["user", "month"])]

    @staticmethod
    def current_month() -> str:
        return timezone.now().strftime("%Y-%m")
