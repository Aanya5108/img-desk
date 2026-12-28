"""Sets up Celery.
 Django's settings tell it where Redis is
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("img_desk")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()