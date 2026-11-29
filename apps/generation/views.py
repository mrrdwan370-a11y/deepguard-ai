import io
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django_ratelimit.decorators import ratelimit

from apps.core.models import AuditLog
from apps.generation.models import CharacterProfile, ConsentRecord, GeneratedMedia, GenerationTask
from services import quotas, runner


@login_required
def studio(request):
    tasks = (GenerationTask.objects.filter(user=request.user)
             .select_related("media", "character").order_by("-created_at")[:40])
    characters = CharacterProfile.objects.filter(user=request.user)
    return render(request, "generation/studio.html", {"tasks": tasks, "characters": characters})


@login_required
@ratelimit(key="user", rate="30/h", method="POST", block=True)
def generate_image(request):
    if request.method != "POST":
        return redirect("generation:studio")
    prompt = request.POST.get("prompt", "").strip()
    if not prompt:
        messages.error(request, _("Write a prompt first."))
        return redirect("generation:studio")
    def _dim(name, default):
        try:
            return max(256, min(int(request.POST.get(name, default)), 1024))
        except ValueError:
            return default
    seed_raw = request.POST.get("seed", "").strip()
    seed = None
    if seed_raw:
        try:
            seed = int(seed_raw)
        except ValueError:
            seed = None
    character = None
    char_id = request.POST.get("character", "").strip()
    kind = GenerationTask.Kind.IMAGE
    if char_id:
        character = get_object_or_404(CharacterProfile, pk=char_id, user=request.user)
        kind = GenerationTask.Kind.CHARACTER
    try:
        quotas.consume(request.user, "generation_credits")
    except quotas.QuotaExceeded:
        messages.warning(request, _("You are out of generation credits for this month on your plan."))
        return redirect("billing:plans")
    task = GenerationTask.objects.create(
        user=request.user, kind=kind, prompt=prompt,
        negative_prompt=request.POST.get("negative_prompt", "")[:1000],
        width=_dim("width", 768), height=_dim("height", 768),
        seed=seed, character=character)
    AuditLog.objects.create(user=request.user, action=AuditLog.Action.GENERATION_RUN,
                            detail={"task": task.pk, "kind": kind})
    runner.submit_generation(task.pk)
    return redirect("generation:task_status", pk=task.pk)


@login_required
def video_studio(request):
    """Honest unavailability: no free real video-generation model exists that
    we can run or call. The page explains this instead of simulating."""
    return render(request, "generation/video_studio.html")


@login_required
def task_status(request, pk: int):
    task = get_object_or_404(GenerationTask.objects.select_related("media", "character"),
                             pk=pk, user=request.user)
    return render(request, "generation/task_status.html", {"task": task})


@login_required
def task_status_json(request, pk: int):
    task = get_object_or_404(GenerationTask, pk=pk, user=request.user)
    payload = {"status": task.status, "error": task.error_message}
    if hasattr(task, "media"):
        payload["media_url"] = task.media.file.url
    return JsonResponse(payload)


@login_required
def characters(request):
    items = CharacterProfile.objects.filter(user=request.user)
    return render(request, "generation/characters.html", {"characters": items})


@login_required
def character_create(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:120]
        description = request.POST.get("description", "").strip()
        fictional = bool(request.POST.get("confirmed_fictional"))
        if not name or not description:
            messages.error(request, _("Name and appearance description are required."))
        elif not fictional:
            messages.error(request, _("Characters must be confirmed fictional."))
        else:
            CharacterProfile.objects.create(
                user=request.user, name=name, description=description,
                style=request.POST.get("style", "")[:160], confirmed_fictional=True)
            messages.success(request, _("Character created."))
            return redirect("generation:characters")
    return render(request, "generation/character_form.html")


@login_required
def character_delete(request, pk: int):
    character = get_object_or_404(CharacterProfile, pk=pk, user=request.user)
    if request.method == "POST":
        character.delete()
        messages.success(request, _("Character deleted."))
    return redirect("generation:characters")


@login_required
def consents(request):
    if request.method == "POST":
        name = request.POST.get("subject_full_name", "").strip()[:160]
        statement = request.POST.get("consent_statement", "").strip()
        if not name or not statement:
            messages.error(request, _("Subject name and consent statement are required."))
        else:
            record = ConsentRecord(
                user=request.user, subject_full_name=name,
                relationship=request.POST.get("relationship", "")[:120],
                consent_statement=statement)
            if "evidence_file" in request.FILES:
                record.evidence_file = request.FILES["evidence_file"]
            record.save()
            AuditLog.objects.create(user=request.user, action=AuditLog.Action.CONSENT_RECORDED,
                                    detail={"consent": record.pk})
            messages.success(request, _(
                "Consent recorded. Note: real-person identity transformation is disabled on this "
                "deployment; the record keeps the safety gate real and auditable."))
            return redirect("generation:consents")
    records = ConsentRecord.objects.filter(user=request.user)
    return render(request, "generation/consents.html", {"records": records})


@login_required
def download_labeled(request, pk: int):
    """Serve the generated image with a visible 'AI-GENERATED' stamp burned
    in, so any copy carries the label."""
    media = get_object_or_404(GeneratedMedia.objects.select_related("task"), pk=pk, task__user=request.user)
    from PIL import Image, ImageDraw
    img = Image.open(media.file).convert("RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    band_h = max(28, img.height // 22)
    draw.rectangle([0, img.height - band_h, img.width, img.height], fill=(0, 0, 0, 160))
    label = "AI-GENERATED - DEEPGUARD AI"
    try:
        from PIL import ImageFont
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(16, band_h - 12))
    except Exception:
        font = ImageFont.load_default()
    draw.text((10, img.height - band_h + (band_h - 16) // 2 - 6), label, fill=(255, 255, 255, 255), font=font)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return FileResponse(buf, as_attachment=True, filename=f"deepguard_ai_generated_{media.pk}.jpg")


@login_required
def provenance_json(request, pk: int):
    media = get_object_or_404(GeneratedMedia.objects.select_related("task"), pk=pk, task__user=request.user)
    return JsonResponse(media.provenance, json_dumps_params={"ensure_ascii": False, "indent": 2})
