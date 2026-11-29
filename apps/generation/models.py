import random

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel


def default_seed() -> int:
    return random.randint(1, 2**31 - 1)


class CharacterProfile(TimeStampedModel):
    """A fictional character. Consistency is prompt + seed based; the UI
    states plainly that this is not identity embedding."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="characters")
    name = models.CharField(max_length=120)
    description = models.TextField(help_text="Appearance, outfit, distinguishing features")
    style = models.CharField(max_length=160, blank=True, help_text="e.g. cinematic, anime, watercolor")
    seed = models.BigIntegerField(default=default_seed)
    confirmed_fictional = models.BooleanField(default=False)

    class Meta:
        unique_together = [("user", "name")]
        ordering = ["name"]

    def composed_prompt(self, scene: str) -> str:
        parts = [self.description.strip()]
        if scene.strip():
            parts.append(scene.strip())
        if self.style.strip():
            parts.append(f"style: {self.style.strip()}")
        return ", ".join(p for p in parts if p)

    def __str__(self):
        return self.name


class ConsentRecord(TimeStampedModel):
    """Verifiable-consent record required before any real-person identity
    transformation. Generation of such transformations is disabled in this
    deployment; the record exists so the gate is real and auditable."""

    class Status(models.TextChoices):
        RECORDED = "recorded", _("Recorded")
        REVOKED = "revoked", _("Revoked")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="consent_records")
    subject_full_name = models.CharField(max_length=160)
    relationship = models.CharField(max_length=120, blank=True)
    consent_statement = models.TextField()
    evidence_file = models.FileField(upload_to="consents/%Y/%m/", blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECORDED, db_index=True)

    def __str__(self):
        return f"consent:{self.subject_full_name} ({self.status})"


class GenerationTask(TimeStampedModel):
    class Kind(models.TextChoices):
        IMAGE = "image", _("Text to image")
        CHARACTER = "character", _("Character scene")
        VIDEO = "video", _("Text to video (unavailable)")

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        RUNNING = "running", _("Running")
        COMPLETED = "completed", _("Completed")
        FAILED = "failed", _("Failed")
        UNAVAILABLE = "unavailable", _("Unavailable on this deployment")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="generation_tasks")
    kind = models.CharField(max_length=16, choices=Kind.choices, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED, db_index=True)
    prompt = models.TextField()
    negative_prompt = models.TextField(blank=True)
    width = models.PositiveIntegerField(default=768)
    height = models.PositiveIntegerField(default=768)
    seed = models.BigIntegerField(null=True, blank=True)
    character = models.ForeignKey(CharacterProfile, on_delete=models.SET_NULL, null=True, blank=True)
    provider = models.CharField(max_length=40, default="")
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"gen#{self.pk} {self.kind} {self.status}"


class GeneratedMedia(TimeStampedModel):
    task = models.OneToOneField(GenerationTask, on_delete=models.CASCADE, related_name="media")
    file = models.ImageField(upload_to="generated/%Y/%m/", max_length=500)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    seed = models.BigIntegerField(null=True, blank=True)
    provider = models.CharField(max_length=40)
    labeled_ai_generated = models.BooleanField(default=True)
    provenance = models.JSONField(default=dict, blank=True,
        help_text="Our own provenance record (C2PA signing is not integrated).")

    def __str__(self):
        return f"media for gen#{self.task_id}"
