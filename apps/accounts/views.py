from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django_ratelimit.decorators import ratelimit

from apps.core.models import AuditLog


def client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    return fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")


class RegisterForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "email", "first_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            from django.core.exceptions import ValidationError
            raise ValidationError(_("This email is already registered."))
        return email


@ratelimit(key="ip", rate="10/h", method="POST", block=True)
def register(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        AuditLog.objects.create(user=user, action=AuditLog.Action.REGISTER, ip_address=client_ip(request))
        login(request, user)
        messages.success(request, _("Welcome to DEEPGUARD AI. Your account is ready."))
        return redirect("core:dashboard")
    return render(request, "registration/register.html", {"form": form})


@ratelimit(key="ip", rate="20/h", method="POST", block=True)
def login_view(request):
    from django.contrib.auth.views import LoginView
    return LoginView.as_view(template_name="registration/login.html",
                             redirect_authenticated_user=True)(request)


@login_required
def settings_view(request):
    profile = request.user.profile
    if request.method == "POST":
        profile.display_name = request.POST.get("display_name", "")[:120]
        profile.organization = request.POST.get("organization", "")[:160]
        lang = request.POST.get("preferred_language", "en")
        profile.preferred_language = lang if lang in ("en", "ar") else "en"
        profile.receive_notifications = bool(request.POST.get("receive_notifications"))
        profile.save()
        messages.success(request, _("Settings saved."))
        return redirect("accounts:settings")
    return render(request, "registration/settings.html", {"profile": profile})
