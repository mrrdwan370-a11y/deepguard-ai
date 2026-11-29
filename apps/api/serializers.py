from django.contrib.auth.models import User
from rest_framework import serializers

from apps.detection.models import DetectionResult, DetectionTask, FrameAnalysis, UploadedMedia
from apps.generation.models import CharacterProfile, GeneratedMedia, GenerationTask
from apps.reports.models import ForensicReport


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ("username", "email", "password", "first_name")

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    plan = serializers.CharField(source="subscription.plan", read_only=True, default="free")
    display_name = serializers.CharField(source="profile.display_name", read_only=True, default="")

    class Meta:
        model = User
        fields = ("id", "username", "email", "first_name", "display_name", "plan", "date_joined")


class UploadedMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = UploadedMedia
        fields = ("id", "media_type", "original_name", "mime_type", "size_bytes", "sha256", "created_at")


class FrameAnalysisSerializer(serializers.ModelSerializer):
    class Meta:
        model = FrameAnalysis
        fields = ("frame_index", "timestamp_ms", "fake_score", "faces_found", "suspicious")


class DetectionResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = DetectionResult
        fields = ("verdict", "fake_score", "real_score", "model_name", "model_version",
                  "backend", "faces_detected", "explanation", "limitations", "processing_ms")


class DetectionTaskSerializer(serializers.ModelSerializer):
    media = UploadedMediaSerializer(read_only=True)
    result = DetectionResultSerializer(read_only=True)
    frames = FrameAnalysisSerializer(many=True, read_only=True)
    audio_fake_score = serializers.FloatField(source="audio_analysis.fake_score", read_only=True, default=None)

    class Meta:
        model = DetectionTask
        fields = ("id", "kind", "status", "error_message", "created_at", "finished_at",
                  "media", "result", "frames", "audio_fake_score")


class CharacterProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CharacterProfile
        fields = ("id", "name", "description", "style", "seed", "confirmed_fictional", "created_at")
        read_only_fields = ("seed",)


class GeneratedMediaSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = GeneratedMedia
        fields = ("id", "url", "width", "height", "seed", "provider",
                  "labeled_ai_generated", "provenance", "created_at")

    def get_url(self, obj):
        request = self.context.get("request")
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url


class GenerationTaskSerializer(serializers.ModelSerializer):
    media = GeneratedMediaSerializer(read_only=True)

    class Meta:
        model = GenerationTask
        fields = ("id", "kind", "status", "prompt", "negative_prompt", "width", "height",
                  "seed", "character", "provider", "error_message", "created_at", "finished_at", "media")
        read_only_fields = ("status", "provider", "error_message", "seed", "media")


class ForensicReportSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ForensicReport
        fields = ("id", "task", "language", "sha256", "created_at", "download_url")

    def get_download_url(self, obj):
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(f"/reports/{obj.pk}/download/")
        return f"/reports/{obj.pk}/download/"
