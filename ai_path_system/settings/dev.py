"""Development settings — friendly defaults, no production hardening."""
from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool('DJANGO_DEBUG', default=True)
ALLOWED_HOSTS = env.list('DJANGO_ALLOWED_HOSTS', default=['*'])

INTERNAL_IPS = ['127.0.0.1']

# Local memory cache — keep things simple in dev.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'dev-cache',
    }
}

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
