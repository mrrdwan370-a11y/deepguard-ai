import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django_ratelimit.decorators import ratelimit

from apps.core.models import AuditLog
from apps.detection.models import DetectionTask, UploadedMedia
from services import media as media_utils
from services import quotas, runner

KIND_BY_TYPE = {"image": DetectionTask.Kind.IMAGE, "video": DetectionTask.Kind.VIDEO,
                "audio": DetectionTask.Kind.AUDIO}


@login_required
def center(request):
    return render(request, "detection/center.html")


@login_required
@ratelimit(key="user", rate="30/h", method="POST", block=True)
def upload(request, media_type: str):
    if media_type not in KIND_BY_TYPE:
        from django.http import Http404
        raise Http404
    if request.method != "POST":
        return render(request, "detection/upload.html", {"media_type": media_type})
    fileobj = request.FILES.get("file")
    if not fileobj:
        messages.error(request, _("Choose a file first."))
        return render(request, "detection/upload.html", {"media_type": media_type})
    try:
        media_utils.validate_upload(fileobj, media_type, fileobj.content_type or "")
    except media_utils.ValidationError as exc:
        messages.error(request, str(exc))
        return render(request, "detection/upload.html", {"media_type": media_type})
    try:
        quotas.consume(request.user, f"{media_type}_analyses")
    except quotas.QuotaExceeded as exc:
        messages.warning(request, _("Monthly quota reached for this analysis type on your plan."))
        return redirect("billing:plans")
    sha = UploadedMedia.hash_file(fileobj)
    exif = {}
    if media_type == "image":
        exif = media_utils.extract_exif(fileobj.read())
        fileobj.seek(0)
    media = UploadedMedia.objects.create(
        user=request.user, file=fileobj, media_type=media_type,
        original_name=fileobj.name[:290], mime_type=fileobj.content_type or "",
        size_bytes=fileobj.size, sha256=sha, exif_metadata=exif)
    task = DetectionTask.objects.create(user=request.user, media=media, kind=KIND_BY_TYPE[media_type])
    AuditLog.objects.create(user=request.user, action=AuditLog.Action.DETECTION_RUN,
                            detail={"task": task.pk, "kind": media_type, "sha256": sha})
    runner.submit_detection(task.pk)
    return redirect("detection:status", pk=task.pk)


@login_required
def status(request, pk: int):
    task = get_object_or_404(DetectionTask.objects.select_related("media", "result"), pk=pk, user=request.user)
    return render(request, "detection/status.html", {"task": task})


@login_required
def status_json(request, pk: int):
    task = get_object_or_404(DetectionTask, pk=pk, user=request.user)
    payload = {"status": task.status, "error": task.error_message}
    if hasattr(task, "result"):
        r = task.result
        payload["result"] = {"verdict": r.verdict, "fake_score": r.fake_score,
                             "real_score": r.real_score, "faces": r.faces_detected}
    return JsonResponse(payload)


@login_required
def result(request, pk: int):
    task = get_object_or_404(
        DetectionTask.objects.select_related("media", "result")
        .prefetch_related("frames"), pk=pk, user=request.user)
    if not hasattr(task, "result"):
        return redirect("detection:status", pk=task.pk)
    frames = list(task.frames.all())
    chart = json.dumps({"labels": [round(f.timestamp_ms / 1000, 1) for f in frames],
                        "scores": [f.fake_score for f in frames]})
    audio = getattr(task, "audio_analysis", None)
    suspicious = [f for f in frames if f.suspicious]
    return render(request, "detection/result.html", {
        "task": task, "result": task.result, "frames": frames, "chart": chart,
        "audio": audio, "suspicious": suspicious,
        "explanation_json": json.dumps(task.result.explanation, indent=2, ensure_ascii=False),
    })


@login_required
def history(request):
    tasks = (DetectionTask.objects.filter(user=request.user)
             .select_related("media", "result").order_by("-created_at")[:100])
    return render(request, "detection/history.html", {"tasks": tasks})
