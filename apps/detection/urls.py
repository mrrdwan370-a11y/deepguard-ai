from django.urls import path
from . import views

app_name = "detection"

urlpatterns = [
    path("", views.center, name="center"),
    path("upload/<str:media_type>/", views.upload, name="upload"),
    path("task/<int:pk>/", views.status, name="status"),
    path("task/<int:pk>/json/", views.status_json, name="status_json"),
    path("task/<int:pk>/result/", views.result, name="result"),
    path("history/", views.history, name="history"),
]
