from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class ForensicReport(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="forensic_reports")
    task = models.ForeignKey("detection.DetectionTask", on_delete=models.CASCADE, related_name="reports")
    pdf = models.FileField(upload_to="reports/%Y/%m/", max_length=500)
    language = models.CharField(max_length=8, default="en")
    sha256 = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("task", "language")]

    def __str__(self):
        return f"report#{self.pk} task:{self.task_id}"
