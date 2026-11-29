"""Plan quota enforcement over the real usage ledger."""
from __future__ import annotations

from django.db import transaction
from django.db.models import F

from apps.billing.models import Subscription, UsageCredit


class QuotaExceeded(Exception):
    def __init__(self, kind: str, limit: int):
        self.kind = kind
        self.limit = limit
        super().__init__(f"monthly {kind} quota ({limit}) exhausted on your plan")


KIND_FOR_TASK = {"image": "image_analyses", "video": "video_analyses", "audio": "audio_analyses",
                 "generation": "generation_credits", "report": "reports"}


def get_subscription(user) -> Subscription:
    sub, _ = Subscription.objects.get_or_create(user=user)
    return sub


@transaction.atomic
def consume(user, kind: str) -> None:
    sub = get_subscription(user)
    limit = sub.quotas().get(kind, 0)
    credit, _ = UsageCredit.objects.select_for_update().get_or_create(
        user=user, month=UsageCredit.current_month(), kind=kind)
    if credit.used >= limit:
        raise QuotaExceeded(kind, limit)
    credit.used = F("used") + 1
    credit.save(update_fields=["used"])


@transaction.atomic
def refund(user, kind: str) -> None:
    try:
        credit = UsageCredit.objects.select_for_update().get(
            user=user, month=UsageCredit.current_month(), kind=kind)
    except UsageCredit.DoesNotExist:
        return
    if credit.used > 0:
        credit.used = F("used") - 1
        credit.save(update_fields=["used"])


def usage_summary(user) -> dict:
    sub = get_subscription(user)
    quotas = sub.quotas()
    month = UsageCredit.current_month()
    used = {c.kind: c.used for c in UsageCredit.objects.filter(user=user, month=month)}
    return {"plan": sub.plan, "month": month,
            "kinds": {k: {"used": used.get(k, 0), "limit": q} for k, q in quotas.items()}}
