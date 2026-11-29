"""Background execution: Celery when configured, else a thread pool.
Free-tier hosting has no Redis, so threads are the honest default."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

logger = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="deepguard")


def submit_detection(task_id: int) -> None:
    if settings.USE_CELERY:
        from apps.detection.tasks import run_detection_task
        run_detection_task.delay(task_id)
        return
    from services.pipeline import run_detection_task
    _pool.submit(_guarded, run_detection_task, task_id)


def submit_generation(task_id: int) -> None:
    if settings.USE_CELERY:
        from apps.generation.tasks import run_generation_task
        run_generation_task.delay(task_id)
        return
    from services.genpipeline import run_generation_task
    _pool.submit(_guarded, run_generation_task, task_id)


def _guarded(fn, task_id: int) -> None:
    try:
        fn(task_id)
    except Exception:
        logger.exception("background task %s crashed", task_id)
