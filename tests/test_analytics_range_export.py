"""Date-range filter + CSV export tests."""
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.analytics import services as analytics
from apps.classroom import services as classroom_services
from apps.classroom.models import AssignmentSubmission
from learning.models import CoursePath, Lesson, Module
from learning.services import complete_lesson_for_student, get_or_create_student


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def teacher_user(db):
    u = User.objects.create_user(username='rng_t', password='pw')
    classroom_services.get_or_create_teacher(u, display_name='Range T')
    return u


@pytest.fixture
def teacher(teacher_user):
    return teacher_user.teacher_profile


@pytest.fixture
def student(db):
    u = User.objects.create_user(username='rng_s', password='pw')
    return get_or_create_student(u)


@pytest.fixture
def lessons(db):
    path = CoursePath.objects.create(title='Python', description='', order=1)
    module = Module.objects.create(course_path=path, title='M1', description='', order=1)
    return [
        Lesson.objects.create(module=module, title=f'L{i}', summary='', content='',
                              xp_reward=50, order=i, challenge_answer='ok')
        for i in range(1, 4)
    ]


@pytest.fixture
def class_with_history(teacher, student, lessons):
    """Classroom + 3-lesson assignment + student completing one lesson "long ago" and one "recently"."""
    classroom = classroom_services.create_classroom(teacher, name='C1')
    classroom_services.join_classroom_by_code(student, classroom.invite_code)
    classroom_services.create_assignment(
        teacher=teacher, classroom=classroom, title='HW',
        lesson_ids=[l.id for l in lessons],
    )
    # Recent completion (today)
    complete_lesson_for_student(student, lessons[0], answer='ok')
    # Old completion (60 days ago) — backdate the submission
    complete_lesson_for_student(student, lessons[1], answer='ok')
    old = timezone.now() - timedelta(days=60)
    AssignmentSubmission.objects.filter(
        student=student, lesson=lessons[1],
    ).update(submitted_at=old)
    return classroom


# ---------------------------------------------------------------------------
# Range parsing
# ---------------------------------------------------------------------------

def test_normalize_range_falls_back_on_unknown():
    assert analytics.normalize_range('weird') == analytics.DEFAULT_RANGE
    assert analytics.normalize_range('7d') == '7d'


def test_resolve_since_returns_none_for_all():
    assert analytics.resolve_since('all') is None


def test_resolve_since_returns_aware_datetime():
    since = analytics.resolve_since('7d')
    now = timezone.now()
    assert since is not None
    delta = now - since
    assert timedelta(days=6, hours=23) < delta < timedelta(days=7, hours=1)


# ---------------------------------------------------------------------------
# Service-level windowing
# ---------------------------------------------------------------------------

def test_kpis_window_filters_old_completions(class_with_history):
    classroom = class_with_history
    full = analytics.classroom_kpis(classroom)
    windowed = analytics.classroom_kpis(classroom, since=analytics.resolve_since('7d'))

    # Full period: 2 completed; 7-day window: 1 completed (the recent one)
    assert full['submission_done'] == 2
    assert windowed['submission_done'] == 1
    # Submission_total is the roster size — stable across windows
    assert windowed['submission_total'] == full['submission_total']


def test_heatmap_window_collapses_old_done_to_pending(class_with_history, lessons):
    classroom = class_with_history
    windowed = analytics.classroom_heatmap(
        classroom, since=analytics.resolve_since('7d'),
    )
    # Find the cell for the "old" completion — should now be pending.
    row = windowed['rows'][0]
    cell_for_old = row['cells'][1]  # lesson index 1 = lessons[1] (old completion)
    assert cell_for_old['status'] == 'pending'
    # The recent completion stays completed.
    cell_for_recent = row['cells'][0]
    assert cell_for_recent['status'] == 'completed'


def test_classroom_student_rows_returns_per_student_summary(class_with_history):
    rows = analytics.classroom_student_rows(class_with_history)
    assert len(rows) == 1
    row = rows[0]
    assert row['total'] == 3
    assert row['done'] == 2  # full period


def test_classroom_student_rows_respects_window(class_with_history):
    rows = analytics.classroom_student_rows(
        class_with_history, since=analytics.resolve_since('7d'),
    )
    assert rows[0]['done'] == 1


# ---------------------------------------------------------------------------
# View: range query param
# ---------------------------------------------------------------------------

def _login(client, user):
    user.set_password('pw-12345')
    user.save()
    assert client.login(username=user.username, password='pw-12345')


def test_classroom_dashboard_default_range_is_30d(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('classroom_analytics', args=[class_with_history.id]))
    assert resp.status_code == 200
    assert resp.context['range_key'] == '30d'
    # 30-day window still excludes the 60-days-old completion
    assert resp.context['kpis']['submission_done'] == 1


def test_classroom_dashboard_all_range_includes_old(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('classroom_analytics', args=[class_with_history.id]) + '?range=all')
    assert resp.status_code == 200
    assert resp.context['range_key'] == 'all'
    assert resp.context['kpis']['submission_done'] == 2


def test_classroom_dashboard_invalid_range_falls_back(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('classroom_analytics', args=[class_with_history.id]) + '?range=bogus')
    assert resp.status_code == 200
    assert resp.context['range_key'] == analytics.DEFAULT_RANGE


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------

def _csv_body(resp) -> str:
    """Streamed responses need to be consumed to get body."""
    chunks = []
    for chunk in resp.streaming_content:
        if isinstance(chunk, bytes):
            chunks.append(chunk.decode('utf-8'))
        else:
            chunks.append(chunk)
    return ''.join(chunks)


def test_export_students_csv_basics(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(
        reverse('classroom_export_students_csv', args=[class_with_history.id])
        + '?range=all'
    )
    assert resp.status_code == 200
    assert resp['Content-Type'].startswith('text/csv')
    assert 'attachment' in resp['Content-Disposition']
    assert '.csv' in resp['Content-Disposition']

    body = _csv_body(resp)
    # BOM at start so Excel reads UTF-8
    assert body.startswith('﻿')
    # Header row in Chinese
    assert '学生昵称' in body
    # Student appears
    assert 'rng_s' in body


def test_export_students_csv_respects_range(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp_all = c.get(
        reverse('classroom_export_students_csv', args=[class_with_history.id]) + '?range=all'
    )
    resp_7d = c.get(
        reverse('classroom_export_students_csv', args=[class_with_history.id]) + '?range=7d'
    )
    body_all = _csv_body(resp_all)
    body_7d = _csv_body(resp_7d)
    # Both have student row but different "done" counts (2 vs 1).
    assert ',2,3,' in body_all
    assert ',1,3,' in body_7d


def test_export_heatmap_csv(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(
        reverse('classroom_export_heatmap_csv', args=[class_with_history.id]) + '?range=all'
    )
    body = _csv_body(resp)
    assert body.startswith('﻿')
    assert '学生' in body
    # Recent + old both visible as 已完成 under "all" range
    assert '已完成' in body


def test_export_hard_lessons_csv(teacher_user, class_with_history):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(
        reverse('classroom_export_hard_lessons_csv', args=[class_with_history.id])
    )
    body = _csv_body(resp)
    assert body.startswith('﻿')
    assert '关卡' in body
    assert '错答率(%)' in body


def test_export_other_teachers_classroom_forbidden_via_redirect(teacher_user, class_with_history):
    other = User.objects.create_user(username='other_csv', password='pw')
    classroom_services.get_or_create_teacher(other, display_name='Other')
    c = Client()
    _login(c, other)
    resp = c.get(reverse('classroom_export_students_csv', args=[class_with_history.id]))
    # Service returns None → redirect to workspace, no data leak
    assert resp.status_code == 302
