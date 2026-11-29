from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class UserProfile(TimeStampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=120, blank=True)
    organization = models.CharField(max_length=160, blank=True)
    preferred_language = models.CharField(max_length=8, choices=[("en", "English"), ("ar", "العربية")], default="en")
    receive_notifications = models.BooleanField(default=True)

    def __str__(self):
        return self.display_name or self.user.get_username()


from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance)
