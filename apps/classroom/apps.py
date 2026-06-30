from django.apps import AppConfig


class ClassroomConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.classroom'
    label = 'classroom'
    verbose_name = '班级与作业'

    def ready(self):
        # Wire signal handlers (auto-grade on lesson completion).
        from . import signals  # noqa: F401
