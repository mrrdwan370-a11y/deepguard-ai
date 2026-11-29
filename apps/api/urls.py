from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.api import views

router = DefaultRouter()
router.register("detection/tasks", views.DetectionTaskViewSet, basename="api-detection")
router.register("generation/tasks", views.GenerationTaskViewSet, basename="api-generation")
router.register("generation/characters", views.CharacterViewSet, basename="api-characters")
router.register("reports", views.ReportViewSet, basename="api-reports")

urlpatterns = [
    path("auth/register/", views.RegisterView.as_view(), name="api-register"),
    path("auth/login/", views.LoginView.as_view(), name="api-login"),
    path("auth/logout/", views.LogoutView.as_view(), name="api-logout"),
    path("auth/profile/", views.ProfileView.as_view(), name="api-profile"),
    path("detection/upload/", views.DetectionUploadView.as_view(), name="api-detection-upload"),
    path("generation/create/", views.GenerationCreateView.as_view(), name="api-generation-create"),
    path("admin/stats/", views.AdminStatsView.as_view(), name="api-admin-stats"),
    path("", include(router.urls)),
]
