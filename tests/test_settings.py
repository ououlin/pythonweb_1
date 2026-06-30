"""Smoke tests on the settings package — fails fast if the env-driven config breaks."""
import importlib

import pytest


def test_dev_settings_load():
    module = importlib.import_module('ai_path_system.settings.dev')
    assert module.DEBUG is True or module.DEBUG is False  # boolean, not crash


def test_test_settings_use_in_memory_db():
    module = importlib.import_module('ai_path_system.settings.test')
    name = module.DATABASES['default']['NAME']
    assert name == ':memory:' or 'memory' in str(name).lower()


def test_prod_requires_allowed_hosts(monkeypatch):
    monkeypatch.setenv('DJANGO_ALLOWED_HOSTS', '*')
    monkeypatch.setenv('DJANGO_SECRET_KEY', 'django-insecure-still-bad')
    # importing prod with the bad config should raise
    if 'ai_path_system.settings.prod' in list(globals()):
        pass
    import sys
    sys.modules.pop('ai_path_system.settings.prod', None)
    with pytest.raises(RuntimeError):
        importlib.import_module('ai_path_system.settings.prod')
