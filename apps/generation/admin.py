from django.contrib import admin
from apps.generation.models import CharacterProfile, ConsentRecord, GeneratedMedia, GenerationTask


@admin.register(CharacterProfile)
class CharacterProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "seed", "confirmed_fictional", "created_at")
    search_fields = ("name", "user__username")


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    list_display = ("subject_full_name", "user", "status", "created_at")
    list_filter = ("status",)


class MediaInline(admin.StackedInline):
    model = GeneratedMedia
    extra = 0


@admin.register(GenerationTask)
class GenerationTaskAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "kind", "status", "provider", "created_at")
    list_filter = ("kind", "status", "provider")
    inlines = [MediaInline]
