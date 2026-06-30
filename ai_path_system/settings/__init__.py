"""Settings package.

Default to development settings. Override via ``DJANGO_SETTINGS_MODULE``
environment variable (e.g. ``ai_path_system.settings.prod``).
"""
import os

_env = os.environ.get('DJANGO_ENV', 'dev').lower()

if _env in ('prod', 'production'):
    from .prod import *  # noqa: F401,F403
elif _env in ('test', 'testing'):
    from .test import *  # noqa: F401,F403
else:
    from .dev import *  # noqa: F401,F403
