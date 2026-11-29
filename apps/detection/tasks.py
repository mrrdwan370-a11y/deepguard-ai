from deepguard.celery import app as celery_app
from services.pipeline import run_detection_task as _run


@celery_app.task(bind=True, max_retries=0)
def run_detection_task(self, task_id: int) -> None:
    _run(task_id)
