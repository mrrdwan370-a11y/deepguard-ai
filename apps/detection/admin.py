from django.contrib import admin
from apps.detection.models import (
    AudioAnalysis, DetectionResult, DetectionTask, FrameAnalysis, UploadedMedia,
)


@admin.register(UploadedMedia)
class UploadedMediaAdmin(admin.ModelAdmin):
    list_display = ("original_name", "user", "media_type", "size_bytes", "sha256", "created_at")
    list_filter = ("media_type",)
    search_fields = ("original_name", "sha256", "user__username")


class FrameInline(admin.TabularInline):
    model = FrameAnalysis
    extra = 0


@admin.register(DetectionTask)
class DetectionTaskAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "kind", "status", "created_at", "finished_at")
    list_filter = ("kind", "status")
    inlines = [FrameInline]


@admin.register(DetectionResult)
class DetectionResultAdmin(admin.ModelAdmin):
    list_display = ("task", "verdict", "fake_score", "model_name", "backend", "processing_ms")
    list_filter = ("verdict", "backend")


@admin.register(AudioAnalysis)
class AudioAnalysisAdmin(admin.ModelAdmin):
    list_display = ("task", "duration_seconds", "fake_score", "model_name")
