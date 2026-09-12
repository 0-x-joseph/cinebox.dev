from django.urls import path
from apps.health.views import (
    health_check,
    health_check_detailed,
    liveness_check,
    readiness_check,
)

urlpatterns = [
    path("", health_check, name="simple-health"),
    path("detailed/", health_check_detailed, name="simple-health-detailed"),
    path("live/", liveness_check, name="liveness-check"),
    path("ready/", readiness_check, name="readiness-check"),
    # path("metrics/", None, name="metrics"),
]
