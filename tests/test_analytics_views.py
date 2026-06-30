"""Smoke tests for the dashboard HTTP layer."""
import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from apps.classroom import services as classroom_services
from learning.services import get_or_create_student


@pytest.fixture
def teacher_user(db):
    u = User.objects.create_user(username='dash_t', password='pw')
    classroom_services.get_or_create_teacher(u, display_name='Dash T')
    return u


@pytest.fixture
def student_user(db):
    u = User.objects.create_user(username='dash_s', password='pw')
    get_or_create_student(u)
    return u


def _login(client, user):
    user.set_password('pw-12345')
    user.save()
    assert client.login(username=user.username, password='pw-12345')


def test_classroom_dashboard_requires_teacher(student_user):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('classroom_analytics', args=[999]))
    assert resp.status_code == 403


def test_classroom_dashboard_renders(teacher_user):
    teacher = teacher_user.teacher_profile
    classroom = classroom_services.create_classroom(teacher, name='Cool Class')
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('classroom_analytics', args=[classroom.id]))
    assert resp.status_code == 200
    assert b'Cool Class' in resp.content
    assert b'\xe7\x83\xad\xe5\x8a\x9b\xe5\x9b\xbe' in resp.content  # "热力图"


def test_classroom_dashboard_other_teacher_forbidden(teacher_user):
    other = User.objects.create_user(username='other_dash_t', password='pw')
    other_profile = classroom_services.get_or_create_teacher(other, display_name='Other')
    classroom = classroom_services.create_classroom(other_profile, name='Theirs')
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('classroom_analytics', args=[classroom.id]))
    # service returns None → view redirects to teacher_workspace
    assert resp.status_code == 302


def test_student_dashboard_renders(student_user):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('student_analytics'))
    assert resp.status_code == 200
    assert b'radarChart' in resp.content


def test_student_dashboard_anonymous_redirects():
    c = Client()
    resp = c.get(reverse('student_analytics'))
    assert resp.status_code == 302
