from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Notification(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    url = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user_id}: {self.title}"


class AuditLog(TimeStampedModel):
    """Security-relevant events: logins, uploads, inference runs, plan changes."""

    class Action(models.TextChoices):
        LOGIN = "login", _("Login")
        LOGIN_FAILED = "login_failed", _("Login failed")
        REGISTER = "register", _("Register")
        UPLOAD = "upload", _("Upload")
        DETECTION_RUN = "detection_run", _("Detection run")
        GENERATION_RUN = "generation_run", _("Generation run")
        REPORT_GENERATED = "report_generated", _("Report generated")
        PLAN_CHANGE = "plan_change", _("Plan change")
        CONSENT_RECORDED = "consent_recorded", _("Consent recorded")
        ADMIN_ACTION = "admin_action", _("Admin action")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=40, choices=Action.choices, db_index=True)
    detail = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "action", "created_at"])]

    def __str__(self):
        return f"{self.action} by {self.user_id} at {self.created_at}"
