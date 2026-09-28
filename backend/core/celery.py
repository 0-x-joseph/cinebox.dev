import logging.config
import os

from celery import Celery
from celery.signals import setup_logging
from django.conf import settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

app = Celery("ft_transcendence")


app.config_from_object("django.conf:settings", namespace="CELERY")


@setup_logging.connect
def configure_logging(**kwargs):
    """Use Django's ECS handlers instead of Celery's default text formatters."""
    logging.config.dictConfig(settings.LOGGING)


app.autodiscover_tasks()
