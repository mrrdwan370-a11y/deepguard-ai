from django.urls import path
from . import views

app_name = "billing"

urlpatterns = [
    path("", views.plans, name="plans"),
    path("request/<str:plan_key>/", views.request_plan, name="request_plan"),
]
