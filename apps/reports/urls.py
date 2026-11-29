from django.urls import path
from . import views

app_name = "reports"

urlpatterns = [
    path("", views.list_reports, name="list"),
    path("generate/<int:task_id>/", views.generate, name="generate"),
    path("<int:pk>/download/", views.download, name="download"),
]
