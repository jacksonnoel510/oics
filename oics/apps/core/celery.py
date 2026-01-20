"""
Celery configuration for OICS
"""
import os
from celery import Celery
from django.conf import settings

# Set the default Django settings module
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.production')

app = Celery('oics')

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django apps
app.autodiscover_tasks(lambda: settings.INSTALLED_APPS)


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')


# Periodic tasks configuration
from celery.schedules import crontab

app.conf.beat_schedule = {
    # Every 5 minutes
    'monitor-system-health': {
        'task': 'apps.core.tasks.monitor_system_health',
        'schedule': crontab(minute='*/5'),
    },
    
    # Every 15 minutes
    'process-notification-queue': {
        'task': 'apps.core.tasks.process_notification_queue',
        'schedule': crontab(minute='*/15'),
    },
    
    # Every hour
    'run-scheduled-tasks': {
        'task': 'apps.core.tasks.run_scheduled_tasks',
        'schedule': crontab(minute=0),
    },
    
    # Daily at 2 AM
    'run-daily-tasks': {
        'task': 'apps.core.tasks.run_daily_tasks',
        'schedule': crontab(hour=2, minute=0),
    },
    
    # Every Monday at 3 AM
    'run-weekly-tasks': {
        'task': 'apps.core.tasks.run_weekly_tasks',
        'schedule': crontab(hour=3, minute=0, day_of_week=1),
    },
    
    # Daily at 4 AM (cleanup)
    'cleanup-temp-files': {
        'task': 'apps.core.tasks.cleanup_temp_files',
        'schedule': crontab(hour=4, minute=0),
        'kwargs': {'days_old': 1},
    },
    
    # Monthly at 5 AM on 1st day of month
    'update-storage-usage': {
        'task': 'apps.core.tasks.update_storage_usage',
        'schedule': crontab(hour=5, minute=0, day_of_month=1),
    },
}

app.conf.timezone = 'UTC'