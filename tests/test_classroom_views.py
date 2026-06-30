"""Smoke tests on the classroom HTTP layer — URL reverse + templates render."""
import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from apps.classroom import services
from learning.services import get_or_create_student


@pytest.fixture
def teacher_user(db):
    u = User.objects.create_user(username='teacher_x', password='pw-x-12345')
    services.get_or_create_teacher(u, display_name='Teacher X')
    return u


@pytest.fixture
def student_user(db):
    u = User.objects.create_user(username='student_y', password='pw-y-12345')
    get_or_create_student(u)
    return u


def _login(client, user):
    user.set_password('pw-test-456')
    user.save()
    assert client.login(username=user.username, password='pw-test-456')


def test_teacher_register_page_renders():
    c = Client()
    resp = c.get(reverse('teacher_register'))
    assert resp.status_code == 200


def test_teacher_workspace_requires_teacher(student_user):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('teacher_workspace'))
    assert resp.status_code == 403


def test_teacher_workspace_renders_for_teacher(teacher_user):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('teacher_workspace'))
    assert resp.status_code == 200
    assert b'Teacher X' in resp.content


def test_student_classrooms_redirects_anonymous():
    c = Client()
    resp = c.get(reverse('student_classrooms'))
    assert resp.status_code == 302


def test_student_classrooms_renders_for_student(student_user):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('student_classrooms'))
    assert resp.status_code == 200


def test_join_classroom_via_post(student_user, teacher_user):
    teacher = teacher_user.teacher_profile
    classroom = services.create_classroom(teacher, name='Test Class')

    c = Client()
    _login(c, student_user)
    resp = c.post(
        reverse('student_join_classroom'),
        {'invite_code': classroom.invite_code},
        follow=True,
    )
    assert resp.status_code == 200
    assert b'Test Class' in resp.content
