from django.contrib.auth.models import User
from django.db.models import Avg, Count
from rest_framework import generics, permissions, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.api import serializers as sz
from apps.detection.models import DetectionTask, UploadedMedia
from apps.generation.models import CharacterProfile, GenerationTask
from apps.reports.models import ForensicReport
from services import media as media_utils
from services import quotas, runner


class RegisterView(generics.CreateAPIView):
    serializer_class = sz.RegisterSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        user = User.objects.get(username=response.data["username"])
        token, _ = Token.objects.get_or_create(user=user)
        response.data["token"] = token.key
        return response


class LoginView(ObtainAuthToken):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        token = Token.objects.get(key=response.data["token"])
        response.data["user"] = sz.UserSerializer(token.user, context={"request": request}).data
        return response


class LogoutView(APIView):
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProfileView(generics.RetrieveAPIView):
    serializer_class = sz.UserSerializer

    def get_object(self):
        return self.request.user


class DetectionTaskViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = sz.DetectionTaskSerializer

    def get_queryset(self):
        qs = (DetectionTask.objects.filter(user=self.request.user)
              .select_related("media", "result", "audio_analysis").prefetch_related("frames"))
        kind = self.request.query_params.get("kind")
        return qs.filter(kind=kind) if kind else qs


class DetectionUploadView(APIView):
    """multipart: file + kind (image|video|audio). Runs asynchronously."""
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "uploads"

    def post(self, request):
        kind = request.data.get("kind", "")
        fileobj = request.FILES.get("file")
        if kind not in ("image", "video", "audio"):
            return Response({"detail": "kind must be image, video or audio"}, status=400)
        if not fileobj:
            return Response({"detail": "file is required"}, status=400)
        try:
            media_utils.validate_upload(fileobj, kind, fileobj.content_type or "")
        except media_utils.ValidationError as exc:
            return Response({"detail": str(exc)}, status=400)
        try:
            quotas.consume(request.user, f"{kind}_analyses")
        except quotas.QuotaExceeded as exc:
            return Response({"detail": str(exc)}, status=402)
        exif = {}
        if kind == "image":
            exif = media_utils.extract_exif(fileobj.read())
            fileobj.seek(0)
        media = UploadedMedia.objects.create(
            user=request.user, file=fileobj, media_type=kind,
            original_name=fileobj.name[:290], mime_type=fileobj.content_type or "",
            size_bytes=fileobj.size, sha256=UploadedMedia.hash_file(fileobj), exif_metadata=exif)
        task = DetectionTask.objects.create(user=request.user, media=media, kind=kind)
        runner.submit_detection(task.pk)
        return Response(sz.DetectionTaskSerializer(task, context={"request": request}).data, status=201)


class GenerationTaskViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = sz.GenerationTaskSerializer

    def get_queryset(self):
        return (GenerationTask.objects.filter(user=self.request.user)
                .select_related("media", "character"))


class GenerationCreateView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "uploads"

    def post(self, request):
        prompt = (request.data.get("prompt") or "").strip()
        if not prompt:
            return Response({"detail": "prompt is required"}, status=400)
        character = None
        kind = request.data.get("kind", "image")
        if kind == "video":
            return Response({"detail": "text-to-video is not available on this deployment "
                                       "(no free real video model); the task is not simulated."}, status=422)
        if kind == "character":
            try:
                character = CharacterProfile.objects.get(pk=request.data.get("character"), user=request.user)
            except (CharacterProfile.DoesNotExist, ValueError, TypeError):
                return Response({"detail": "valid character id required for kind=character"}, status=400)
        try:
            quotas.consume(request.user, "generation_credits")
        except quotas.QuotaExceeded as exc:
            return Response({"detail": str(exc)}, status=402)
        def _dim(name):
            try:
                return max(256, min(int(request.data.get(name, 768)), 1024))
            except (TypeError, ValueError):
                return 768
        seed = request.data.get("seed")
        try:
            seed = int(seed) if seed is not None else None
        except (TypeError, ValueError):
            seed = None
        task = GenerationTask.objects.create(
            user=request.user, kind=GenerationTask.Kind.CHARACTER if character else GenerationTask.Kind.IMAGE,
            prompt=prompt, negative_prompt=(request.data.get("negative_prompt") or "")[:1000],
            width=_dim("width"), height=_dim("height"), seed=seed, character=character)
        runner.submit_generation(task.pk)
        return Response(sz.GenerationTaskSerializer(task, context={"request": request}).data, status=201)


class CharacterViewSet(viewsets.ModelViewSet):
    serializer_class = sz.CharacterProfileSerializer

    def get_queryset(self):
        return CharacterProfile.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        if not serializer.validated_data.get("confirmed_fictional"):
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"confirmed_fictional": "characters must be confirmed fictional"})
        serializer.save(user=self.request.user)


class ReportViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = sz.ForensicReportSerializer

    def get_queryset(self):
        return ForensicReport.objects.filter(user=self.request.user)


class AdminStatsView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        return Response({
            "users": User.objects.count(),
            "detection_tasks": dict(DetectionTask.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n")),
            "generation_tasks": dict(GenerationTask.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n")),
            "avg_processing_ms": DetectionTask.objects.filter(result__isnull=False)
                .aggregate(avg=Avg("result__processing_ms"))["avg"] or 0,
        })
