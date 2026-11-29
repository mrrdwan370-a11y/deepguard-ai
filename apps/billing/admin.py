from django.contrib import admin, messages
from apps.billing.models import PlanRequest, Subscription, UsageCredit


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "status", "current_period_start")
    list_filter = ("plan", "status")


@admin.register(PlanRequest)
class PlanRequestAdmin(admin.ModelAdmin):
    list_display = ("user", "plan", "status", "created_at")
    list_filter = ("status", "plan")
    actions = ("grant", "decline")

    @admin.action(description="Grant selected plan requests (no payment involved)")
    def grant(self, request, queryset):
        for req in queryset.filter(status=PlanRequest.Status.PENDING):
            sub, _ = Subscription.objects.get_or_create(user=req.user)
            sub.plan = req.plan
            sub.status = Subscription.Status.ACTIVE
            sub.save(update_fields=["plan", "status"])
            req.status = PlanRequest.Status.GRANTED
            req.save(update_fields=["status"])
            from apps.core.models import Notification
            Notification.objects.create(user=req.user, title=f"Plan granted: {req.plan}",
                                        url="/plans/")
        messages.success(request, "Granted.")


    @admin.action(description="Decline selected plan requests")
    def decline(self, request, queryset):
        queryset.filter(status=PlanRequest.Status.PENDING).update(status=PlanRequest.Status.DECLINED)


@admin.register(UsageCredit)
class UsageCreditAdmin(admin.ModelAdmin):
    list_display = ("user", "month", "kind", "used")
    list_filter = ("month", "kind")
