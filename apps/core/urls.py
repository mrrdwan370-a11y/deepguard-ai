from django.urls import path
from . import views

app_name = "core"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("notifications/", views.notifications, name="notifications"),
    path("admin-overview/", views.admin_dashboard, name="admin_dashboard"),
    path("models/", views.model_info, name="model_info"),
]

from django.conf import settings as _s
if _s.DEBUG:
    from django.contrib.auth import login as _login
    from django.contrib.auth.models import User as _U
    from django.shortcuts import redirect as _redir

    def _dev_login(request):
        u, _ = _U.objects.get_or_create(username="demo", defaults={"email": "demo@example.com"})
        u.set_password("demo12345")
        u.save()
        _login(request, u, backend="django.contrib.auth.backends.ModelBackend")
        return _redir("core:dashboard")

    urlpatterns.append(path("dev-login/", _dev_login, name="dev_login"))
