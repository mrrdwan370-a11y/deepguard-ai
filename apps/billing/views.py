from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy as _l

from apps.billing.models import Plan, PlanRequest
from apps.core.models import AuditLog
from services.quotas import get_subscription, usage_summary

PLAN_FEATURES = {
    "free": [_l("20 image analyses / month"), _l("3 video analyses / month"), _l("5 audio analyses / month"),
             _l("10 generation credits / month"), _l("5 forensic reports / month")],
    "pro": [_l("300 image analyses / month"), _l("60 video analyses / month"), _l("100 audio analyses / month"),
            _l("150 generation credits / month"), _l("100 forensic reports / month"), _l("Advanced forensic reports")],
    "business": [_l("2000 image analyses / month"), _l("500 video analyses / month"), _l("800 audio analyses / month"),
                 _l("1000 generation credits / month"), _l("1000 forensic reports / month"),
                 _l("Team accounts"), _l("API access"), _l("Business analytics")],
}


@login_required
def plans(request):
    sub = get_subscription(request.user)
    pending = PlanRequest.objects.filter(user=request.user, status=PlanRequest.Status.PENDING).first()
    return render(request, "billing/plans.html", {
        "subscription": sub,
        "pending_request": pending,
        "usage": usage_summary(request.user),
        "plans": [
            {"key": "free", "name": "Free", "price": "$0", "features": PLAN_FEATURES["free"]},
            {"key": "pro", "name": "Pro", "price": "$19/mo", "features": PLAN_FEATURES["pro"]},
            {"key": "business", "name": "Business", "price": "$79/mo", "features": PLAN_FEATURES["business"]},
        ],
    })


@login_required
def request_plan(request, plan_key: str):
    if plan_key not in (Plan.PRO, Plan.BUSINESS):
        messages.error(request, _("Unknown plan."))
        return redirect("billing:plans")
    existing = PlanRequest.objects.filter(
        user=request.user, plan=plan_key, status=PlanRequest.Status.PENDING).exists()
    if existing:
        messages.info(request, _("You already have a pending request for this plan."))
        return redirect("billing:plans")
    PlanRequest.objects.create(user=request.user, plan=plan_key)
    AuditLog.objects.create(user=request.user, action=AuditLog.Action.PLAN_CHANGE,
                            detail={"requested_plan": plan_key})
    messages.success(request, _(
        "Request recorded. Payments are not integrated yet, so no charge was made: "
        "an administrator reviews each request and grants the plan manually."))
    return redirect("billing:plans")
