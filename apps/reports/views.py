import io

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.core.models import AuditLog
from apps.detection.models import DetectionTask
from apps.reports.models import ForensicReport
from services import quotas
from services.pdfreport import build_report, sha256_bytes


@login_required
def list_reports(request):
    reports = ForensicReport.objects.filter(user=request.user).select_related("task", "task__media")
    completed = (DetectionTask.objects.filter(user=request.user, status=DetectionTask.Status.COMPLETED)
                 .select_related("media", "result").order_by("-created_at")[:50])
    return render(request, "reports/list.html", {"reports": reports, "completed_tasks": completed})


@login_required
def generate(request, task_id: int):
    task = get_object_or_404(DetectionTask.objects.select_related("result", "media"),
                             pk=task_id, user=request.user, status=DetectionTask.Status.COMPLETED)
    lang = getattr(request, "LANGUAGE_CODE", "en")
    existing = ForensicReport.objects.filter(task=task, language=lang).first()
    if existing:
        return redirect("reports:download", pk=existing.pk)
    try:
        quotas.consume(request.user, "reports")
    except quotas.QuotaExceeded:
        messages.warning(request, _("Report quota reached for this month on your plan."))
        return redirect("billing:plans")
    pdf_bytes = build_report(task, lang)
    report = ForensicReport(user=request.user, task=task, language=lang,
                            sha256=sha256_bytes(pdf_bytes))
    report.pdf.save(f"report_task_{task.pk}_{lang}.pdf", ContentFile(pdf_bytes), save=True)
    AuditLog.objects.create(user=request.user, action=AuditLog.Action.REPORT_GENERATED,
                            detail={"report": report.pk, "task": task.pk, "sha256": report.sha256})
    return redirect("reports:download", pk=report.pk)


@login_required
def download(request, pk: int):
    report = get_object_or_404(ForensicReport, pk=pk, user=request.user)
    return FileResponse(io.BytesIO(report.pdf.read()), as_attachment=True,
                        filename=f"deepguard_report_{report.task_id}_{report.language}.pdf",
                        content_type="application/pdf")
