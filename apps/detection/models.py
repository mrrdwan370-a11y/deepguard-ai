import hashlib

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel


def upload_path(instance, filename):
    return f"uploads/{instance.user_id}/{instance.id or 'tmp'}/{filename}"


class UploadedMedia(TimeStampedModel):
    class MediaType(models.TextChoices):
        IMAGE = "image", _("Image")
        VIDEO = "video", _("Video")
        AUDIO = "audio", _("Audio")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="uploads")
    file = models.FileField(upload_to=upload_path, max_length=500)
    media_type = models.CharField(max_length=8, choices=MediaType.choices, db_index=True)
    original_name = models.CharField(max_length=300)
    mime_type = models.CharField(max_length=100)
    size_bytes = models.BigIntegerField()
    sha256 = models.CharField(max_length=64, db_index=True)
    exif_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "media_type", "created_at"])]

    @staticmethod
    def hash_file(fileobj) -> str:
        h = hashlib.sha256()
        for chunk in iter(lambda: fileobj.read(1024 * 1024), b""):
            h.update(chunk)
        fileobj.seek(0)
        return h.hexdigest()

    def __str__(self):
        return f"{self.media_type}:{self.original_name}"


class DetectionTask(TimeStampedModel):
    class Kind(models.TextChoices):
        IMAGE = "image", _("Image analysis")
        VIDEO = "video", _("Video analysis")
        AUDIO = "audio", _("Audio analysis")
        MULTIMODAL = "multimodal", _("Multimodal analysis")

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        RUNNING = "running", _("Running")
        COMPLETED = "completed", _("Completed")
        FAILED = "failed", _("Failed")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="detection_tasks")
    media = models.ForeignKey(UploadedMedia, on_delete=models.CASCADE, related_name="tasks")
    kind = models.CharField(max_length=16, choices=Kind.choices, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED, db_index=True)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "kind", "status", "created_at"])]

    def __str__(self):
        return f"task#{self.pk} {self.kind} {self.status}"


class DetectionResult(TimeStampedModel):
    class Verdict(models.TextChoices):
        LIKELY_FAKE = "likely_fake", _("Likely synthetic / manipulated")
        LIKELY_REAL = "likely_real", _("Likely authentic")
        INCONCLUSIVE = "inconclusive", _("Inconclusive")

    task = models.OneToOneField(DetectionTask, on_delete=models.CASCADE, related_name="result")
    verdict = models.CharField(max_length=16, choices=Verdict.choices, db_index=True)
    fake_score = models.FloatField(help_text="Model score for the synthetic class, 0-1. A score is not the probability that the content is fake.")
    real_score = models.FloatField(default=0.0)
    model_name = models.CharField(max_length=200)
    model_version = models.CharField(max_length=60)
    backend = models.CharField(max_length=20)
    faces_detected = models.PositiveIntegerField(default=0)
    explanation = models.JSONField(default=dict, blank=True)
    limitations = models.JSONField(default=list, blank=True)
    processing_ms = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.task_id}: {self.verdict} ({self.fake_score:.2f})"


class FrameAnalysis(TimeStampedModel):
    task = models.ForeignKey(DetectionTask, on_delete=models.CASCADE, related_name="frames")
    frame_index = models.PositiveIntegerField()
    timestamp_ms = models.PositiveIntegerField()
    fake_score = models.FloatField()
    faces_found = models.PositiveIntegerField(default=0)
    suspicious = models.BooleanField(default=False, db_index=True)
    thumbnail = models.ImageField(upload_to="frames/%Y/%m/", blank=True)

    class Meta:
        ordering = ["frame_index"]
        unique_together = [("task", "frame_index")]


class AudioAnalysis(TimeStampedModel):
    task = models.OneToOneField(DetectionTask, on_delete=models.CASCADE, related_name="audio_analysis")
    duration_seconds = models.FloatField(default=0.0)
    sample_rate = models.PositiveIntegerField(default=0)
    channels = models.PositiveIntegerField(default=1)
    fake_score = models.FloatField(null=True, blank=True)
    model_name = models.CharField(max_length=200, blank=True)
    av_sync_note = models.CharField(max_length=300, blank=True)
    details = models.JSONField(default=dict, blank=True)
