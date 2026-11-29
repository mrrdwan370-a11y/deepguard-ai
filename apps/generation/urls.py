from django.urls import path
from . import views

app_name = "generation"

urlpatterns = [
    path("", views.studio, name="studio"),
    path("generate/", views.generate_image, name="generate_image"),
    path("video/", views.video_studio, name="video_studio"),
    path("task/<int:pk>/", views.task_status, name="task_status"),
    path("task/<int:pk>/json/", views.task_status_json, name="task_status_json"),
    path("characters/", views.characters, name="characters"),
    path("characters/new/", views.character_create, name="character_create"),
    path("characters/<int:pk>/delete/", views.character_delete, name="character_delete"),
    path("consents/", views.consents, name="consents"),
    path("media/<int:pk>/download/", views.download_labeled, name="download_labeled"),
    path("media/<int:pk>/provenance/", views.provenance_json, name="provenance_json"),
]
