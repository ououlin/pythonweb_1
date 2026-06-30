"""Production settings — hardened defaults, secrets via env vars."""
from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

# DJANGO_ALLOWED_HOSTS is required in prod — fail fast if missing.
ALLOWED_HOSTS = env.list('DJANGO_ALLOWED_HOSTS')
if not ALLOWED_HOSTS or ALLOWED_HOSTS == ['*']:
    raise RuntimeError(
        'DJANGO_ALLOWED_HOSTS must be set to an explicit host list in production.'
    )

if SECRET_KEY.startswith('django-insecure-'):  # noqa: F405
    raise RuntimeError('DJANGO_SECRET_KEY must be overridden in production.')


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------

SECURE_SSL_REDIRECT = env.bool('DJANGO_SSL_REDIRECT', default=True)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_HSTS_SECONDS = env.int('DJANGO_HSTS_SECONDS', default=60 * 60 * 24 * 30)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

CSRF_TRUSTED_ORIGINS = env.list('DJANGO_CSRF_TRUSTED_ORIGINS', default=[])


# ---------------------------------------------------------------------------
# Cache — Redis when REDIS_URL is set; else fall back to local memory.
# ---------------------------------------------------------------------------

_redis_url = env('REDIS_URL', default='')
if _redis_url:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': _redis_url,
        }
    }
    SESSION_ENGINE = 'django.contrib.sessions.backends.cache'
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'prod-cache',
        }
    }


# ---------------------------------------------------------------------------
# Email — SMTP from env (kept optional for now).
# ---------------------------------------------------------------------------

EMAIL_BACKEND = env('DJANGO_EMAIL_BACKEND', default='django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = env('EMAIL_HOST', default='')
EMAIL_PORT = env.int('EMAIL_PORT', default=587)
EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = env.bool('EMAIL_USE_TLS', default=True)
EMAIL_USE_SSL = env.bool('EMAIL_USE_SSL', default=False)
EMAIL_TIMEOUT = env.int('EMAIL_TIMEOUT', default=10)
# DEFAULT_FROM_EMAIL / SITE_URL inherit from base (env-driven there too)
