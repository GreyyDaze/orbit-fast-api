from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "orbit",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    timezone="UTC",
    beat_schedule={
        "purge-expired-data-every-day": {
            "task": "app.tasks.purge.purge_data",
            "schedule": 86400,
        },
    },
)
