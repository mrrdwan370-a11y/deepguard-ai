"""Generation pipeline: real image generation via the configured provider.
Text-to-video is NOT available on this deployment (no free real model);
such tasks are marked UNAVAILABLE instead of being simulated."""
from __future__ import annotations

import logging
import random
import time

from django.core.files.base import ContentFile
from django.utils import timezone

from apps.generation.models import GeneratedMedia, GenerationTask
from services import pollinations

logger = logging.getLogger(__name__)


def run_generation_task(task_id: int) -> None:
    task = GenerationTask.objects.select_related("character", "user").get(pk=task_id)
    if task.kind == GenerationTask.Kind.VIDEO:
        task.status = GenerationTask.Status.UNAVAILABLE
        task.error_message = ("Text-to-video generation is not available on this deployment: "
                              "there is no free, real video-generation model we can run or call. "
                              "This task was not simulated.")
        task.finished_at = timezone.now()
        task.save(update_fields=["status", "error_message", "finished_at"])
        return
    task.status = GenerationTask.Status.RUNNING
    task.started_at = timezone.now()
    task.error_message = ""
    task.save(update_fields=["status", "started_at", "error_message"])
    started = time.monotonic()
    try:
        prompt = task.prompt
        seed = task.seed
        if task.kind == GenerationTask.Kind.CHARACTER and task.character:
            prompt = task.character.composed_prompt(task.prompt)
            seed = task.character.seed
        if seed is None:
            seed = random.randint(1, 2**31 - 1)
        image_bytes, info = pollinations.generate_image(
            prompt, task.width, task.height, seed)
        provenance = {
            "generator": "DEEPGUARD AI",
            "provider": "pollinations.ai (FLUX)",
            "prompt": prompt,
            "seed": seed,
            "created_at": timezone.now().isoformat(),
            "ai_generated": True,
            "label": "AI-generated image",
            "c2pa": "not integrated; this JSON is the provenance record",
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        }
        media = GeneratedMedia(
            task=task, width=info["width"], height=info["height"], seed=seed,
            provider="pollinations", labeled_ai_generated=True, provenance=provenance,
        )
        media.file.save(f"gen_{task.pk}.jpg", ContentFile(image_bytes), save=False)
        media.save()
        task.provider = "pollinations"
        task.seed = seed
        task.status = GenerationTask.Status.COMPLETED
    except pollinations.GenerationUnavailable as exc:
        task.status = GenerationTask.Status.FAILED
        task.error_message = f"Generation failed: {exc}"
    except Exception as exc:
        logger.exception("generation task %s failed", task_id)
        task.status = GenerationTask.Status.FAILED
        task.error_message = f"Generation error: {exc.__class__.__name__}"
    task.finished_at = timezone.now()
    task.save(update_fields=["status", "error_message", "finished_at", "provider", "seed"])
