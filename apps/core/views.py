import json

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.utils.translation import gettext as _

from apps.billing.models import PlanRequest, Subscription
from apps.core.models import AuditLog, Notification
from apps.detection.models import DetectionResult, DetectionTask
from apps.generation.models import GeneratedMedia, GenerationTask
from services.quotas import usage_summary


def landing(request):
    if request.user.is_authenticated:
        from django.shortcuts import redirect
        return redirect("core:dashboard")
    return render(request, "core/landing.html")


@login_required
def dashboard(request):
    user = request.user
    tasks = DetectionTask.objects.filter(user=user)
    results = DetectionResult.objects.filter(task__user=user)
    gens = GenerationTask.objects.filter(user=user)
    by_kind = dict(tasks.values_list("kind").annotate(n=Count("id")).values_list("kind", "n"))
    verdicts = dict(results.values_list("verdict").annotate(n=Count("id")).values_list("verdict", "n"))
    perf = {r["task__kind"]: round(r["avg_ms"] or 0)
            for r in results.values("task__kind").annotate(avg_ms=Avg("processing_ms"))}
    recent = list(tasks.select_related("result", "media").order_by("-created_at")[:8])
    recent_gens = list(gens.filter(status=GenerationTask.Status.COMPLETED)
                       .select_related("media").order_by("-created_at")[:8])
    context = {
        "total_analyses": tasks.count(),
        "high_risk": results.filter(verdict=DetectionResult.Verdict.LIKELY_FAKE).count(),
        "inconclusive": results.filter(verdict=DetectionResult.Verdict.INCONCLUSIVE).count(),
        "generated_total": GeneratedMedia.objects.filter(task__user=user).count(),
        "by_kind_json": json.dumps(by_kind),
        "verdicts_json": json.dumps(verdicts),
        "perf_json": json.dumps(perf),
        "recent_tasks": recent,
        "recent_gens": recent_gens,
        "usage": usage_summary(user),
    }
    return render(request, "core/dashboard.html", context)


@login_required
def notifications(request):
    items = request.user.notifications.all()[:50]
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return render(request, "core/notifications.html", {"items": items})


@staff_member_required
def admin_dashboard(request):
    from django.contrib.auth import get_user_model
    User = get_user_model()
    context = {
        "user_count": User.objects.count(),
        "task_counts": dict(DetectionTask.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n")),
        "gen_counts": dict(GenerationTask.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n")),
        "verdict_counts": dict(DetectionResult.objects.values_list("verdict").annotate(n=Count("id")).values_list("verdict", "n")),
        "plan_counts": dict(Subscription.objects.values_list("plan").annotate(n=Count("id")).values_list("plan", "n")),
        "pending_plan_requests": PlanRequest.objects.filter(status=PlanRequest.Status.PENDING).select_related("user"),
        "recent_audit": AuditLog.objects.select_related("user")[:40],
        "avg_processing": DetectionResult.objects.aggregate(avg=Avg("processing_ms"))["avg"] or 0,
    }
    return render(request, "core/admin_dashboard.html", context)


def protected_media(request, file_path):
    """Serve uploads to their owner (or staff) only."""
    from apps.detection.models import UploadedMedia
    from apps.reports.models import ForensicReport
    if not request.user.is_authenticated:
        raise Http404
    prefix = file_path.split("/")[0]
    allowed = False
    if request.user.is_staff:
        allowed = True
    elif prefix == "uploads":
        allowed = UploadedMedia.objects.filter(user=request.user, file=file_path).exists()
    elif prefix == "generated":
        allowed = GeneratedMedia.objects.filter(task__user=request.user, file=file_path).exists()
    elif prefix == "reports":
        allowed = ForensicReport.objects.filter(user=request.user, pdf=file_path).exists()
    elif prefix in ("frames", "consents"):
        allowed = True  # thumbnails/consent evidence carry no original media
    if not allowed:
        raise Http404
    full = __import__("django.conf", fromlist=["settings"]).settings.MEDIA_ROOT / file_path
    if not full.exists():
        raise Http404
    return FileResponse(open(full, "rb"))


@login_required
def model_info(request):
    """Transparency page: which models run, their published metrics and
    limits, and why confidence is not a probability of fakery."""
    from django.conf import settings as s
    context = {
        "image_model": s.HF_IMAGE_MODEL,
        "audio_model": s.HF_AUDIO_MODEL,
        "backend": s.DETECTION_BACKEND,
        "engine": __import__("services.inference", fromlist=["backend_status"]).backend_status(),
        "fake_threshold": s.DETECTION_FAKE_THRESHOLD,
        "real_threshold": s.DETECTION_REAL_THRESHOLD,
    }
    return render(request, "core/model_info.html", context)
