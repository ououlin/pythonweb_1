import pytest
from django.contrib.auth.models import User
from django.core.cache import cache

from learning.models import CoursePath, Lesson, Module, StudentProfile
from learning.services import get_or_create_student


@pytest.fixture(autouse=True)
def _clear_cache_between_tests():
    """django-ratelimit stores counters in the default cache. Wipe between
    tests so one test's 5/m doesn't bleed into the next."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def user(db):
    return User.objects.create_user(username='alice', password='pw-test-123')


@pytest.fixture
def student(user) -> StudentProfile:
    return get_or_create_student(user)


@pytest.fixture
def lesson(db) -> Lesson:
    path = CoursePath.objects.create(title='Python', description='', order=1)
    module = Module.objects.create(course_path=path, title='M1', description='', order=1)
    return Lesson.objects.create(
        module=module,
        title='L1',
        summary='',
        content='',
        xp_reward=50,
        order=1,
        challenge_question='1+1=?',
        challenge_answer='2',
    )
