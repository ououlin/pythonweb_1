"""Base Django settings shared by all environments.

Environment-specific knobs live in ``dev.py`` / ``prod.py`` / ``test.py``.
Reads sensitive values from environment via ``environ.Env``. The repo ships
an ``.env.example`` — copy to ``.env`` for local dev.
"""
from pathlib import Path

import environ


BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_SECRET_KEY=(str, 'django-insecure-change-me-in-prod'),
    DJANGO_ALLOWED_HOSTS=(list, ['*']),
    DATABASE_URL=(str, ''),
    SENTRY_DSN=(str, ''),
    SENTRY_TRACES_SAMPLE_RATE=(float, 0.0),
    SENTRY_ENVIRONMENT=(str, 'dev'),
    LOG_LEVEL=(str, 'INFO'),
    LOG_JSON=(bool, False),
    SITE_URL=(str, 'http://127.0.0.1:8000'),
    DEFAULT_FROM_EMAIL=(str, 'Liou <no-reply@liou.dev>'),
    EMAIL_VERIFICATION_TTL_HOURS=(int, 24),
    EMAIL_RESEND_COOLDOWN_SECONDS=(int, 60),
)
# Load .env if present; safe no-op otherwise.
env_file = BASE_DIR / '.env'
if env_file.exists():
    environ.Env.read_env(str(env_file))


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

SECRET_KEY = env('DJANGO_SECRET_KEY')
DEBUG = env('DJANGO_DEBUG')
ALLOWED_HOSTS = env('DJANGO_ALLOWED_HOSTS')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'learning',
    'apps.classroom',
    'apps.analytics',
    'apps.accounts',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'ai_path_system.middleware.RequestIDMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'ai_path_system.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.accounts.context_processors.account_status',
            ],
        },
    },
]

WSGI_APPLICATION = 'ai_path_system.wsgi.application'
ASGI_APPLICATION = 'ai_path_system.asgi.application'


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

if env('DATABASE_URL'):
    DATABASES = {'default': env.db('DATABASE_URL')}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'home'


# ---------------------------------------------------------------------------
# I18n
# ---------------------------------------------------------------------------

LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Static / media
# ---------------------------------------------------------------------------

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ---------------------------------------------------------------------------
# Email + account lifecycle
# ---------------------------------------------------------------------------

SITE_URL = env('SITE_URL').rstrip('/')
SITE_NAME = 'Liou'
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL')
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_SUBJECT_PREFIX = '[Liou] '
EMAIL_VERIFICATION_TTL = env('EMAIL_VERIFICATION_TTL_HOURS') * 3600
EMAIL_RESEND_COOLDOWN = env('EMAIL_RESEND_COOLDOWN_SECONDS')
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24  # 24h


# ---------------------------------------------------------------------------
# Logging — JSON when LOG_JSON=1, otherwise human-readable.
# ---------------------------------------------------------------------------

LOG_LEVEL = env('LOG_LEVEL')
_LOG_JSON = env('LOG_JSON')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'request_id': {
            '()': 'ai_path_system.logging_utils.RequestIDFilter',
        },
    },
    'formatters': {
        'json': {
            '()': 'ai_path_system.logging_utils.JsonFormatter',
        },
        'verbose': {
            'format': '[%(asctime)s] %(levelname)s %(name)s req=%(request_id)s — %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['request_id'],
            'formatter': 'json' if _LOG_JSON else 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'learning': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
    },
}


# ---------------------------------------------------------------------------
# Sentry — wired here so dev / prod / test inherit the same hook.
# Only initialised when DSN is set.
# ---------------------------------------------------------------------------

SENTRY_DSN = env('SENTRY_DSN')
if SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration

        sentry_sdk.init(
            dsn=SENTRY_DSN,
            integrations=[DjangoIntegration()],
            traces_sample_rate=env('SENTRY_TRACES_SAMPLE_RATE'),
            environment=env('SENTRY_ENVIRONMENT'),
            send_default_pii=False,
        )
    except ImportError:
        # sentry-sdk is in prod requirements only; quietly skip in dev/test.
        pass
