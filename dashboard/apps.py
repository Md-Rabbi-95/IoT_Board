from django.apps import AppConfig

class DashboardConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'dashboard'

    def ready(self):
        # Always try to start; device_poller guards duplicates via _started
        try:
            from .device_poller import start_poller_once
            start_poller_once()
        except Exception:
            pass
