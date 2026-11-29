from django.contrib import admin
from apps.reports.models import ForensicReport


@admin.register(ForensicReport)
class ForensicReportAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "task", "language", "sha256", "created_at")
    list_filter = ("language",)
