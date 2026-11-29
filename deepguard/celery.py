"""Optional Celery app. The platform runs background work in threads by
default (free hosting); set USE_CELERY=true with a broker for production."""
import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "deepguard.settings")
app = Celery("deepguard")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
