"""Student-dashboard time-window behaviour.

Covers:
- ``since`` filtering on overview / radar / strengths / weaknesses
- identity vs windowed split (level / total_xp never bend with window)
- timeline days follow the window key
- the view picks up ``?range=`` and the default is 30d
"""
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.analytics import services as analytics
from learning.models import CoursePath, Lesson, Module, StudentLessonProgress
from learning.services import complete_lesson_for_student, get_or_create_student


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def student_user(db):
    return User.objects.create_user(username='win_s', password='pw')


@pytest.fixture
def student(student_user):
    return get_or_create_student(student_user)


@pytest.fixture
def two_paths(db):
    p1 = CoursePath.objects.create(title='Python', description='', order=1)
    p2 = CoursePath.objects.create(title='Math', description='', order=2)
    m1 = Module.objects.create(course_path=p1, title='M1', description='', order=1)
    m2 = Module.objects.create(course_path=p2, title='M2', description='', order=1)
    lessons_p1 = [
        Lesson.objects.create(module=m1, title=f'P1-L{i}', summary='', content='',
                              xp_reward=50, order=i, challenge_answer='ok')
        for i in range(1, 4)
    ]
    lessons_p2 = [
        Lesson.objects.create(module=m2, title=f'P2-L{i}', summary='', content='',
                              xp_reward=50, order=i, challenge_answer='ok')
        for i in range(1, 3)
    ]
    return lessons_p1, lessons_p2


def _backdate_progress(student, lesson, days):
    """Pin a completion's date to N days ago. Direct ORM is the only way —
    ``complete_lesson_for_student`` always stamps now()."""
    when = timezone.now() - timedelta(days=days)
    StudentLessonProgress.objects.filter(student=student, lesson=lesson).update(completed_at=when)


@pytest.fixture
def student_with_mixed_history(student, two_paths):
    """Student with 2 completions today + 1 from 60 days ago (correct) + 1 from 60 days ago (wrong)."""
    lessons_p1, lessons_p2 = two_paths
    # Recent in Python path
    complete_lesson_for_student(student, lessons_p1[0], answer='ok')   # today, 100
    complete_lesson_for_student(student, lessons_p1[1], answer='wrong')  # today, 60
    # Old in Python path (correct)
    complete_lesson_for_student(student, lessons_p1[2], answer='ok')
    _backdate_progress(student, lessons_p1[2], days=60)
    # Old in Math path (wrong)
    complete_lesson_for_student(student, lessons_p2[0], answer='wrong')
    _backdate_progress(student, lessons_p2[0], days=60)
    return student


# ---------------------------------------------------------------------------
# Overview windowing
# ---------------------------------------------------------------------------

def test_overview_identity_fields_are_lifetime(student_with_mixed_history):
    overview_all = analytics.student_overview(student_with_mixed_history)
    overview_win = analytics.student_overview(
        student_with_mixed_history, since=analytics.resolve_since('7d'),
    )
    # Identity stays constant regardless of window
    assert overview_all['level'] == overview_win['level']
    assert overview_all['total_xp'] == overview_win['total_xp']
    assert overview_all['all_time_completed'] == 4
    assert overview_win['all_time_completed'] == 4
    assert overview_all['all_time_completion_pct'] == overview_win['all_time_completion_pct']


def test_overview_window_scopes_completed_count(student_with_mixed_history):
    full = analytics.student_overview(student_with_mixed_history)
    windowed = analytics.student_overview(
        student_with_mixed_history, since=analytics.resolve_since('7d'),
    )
    # No since: lifetime (4 completed)
    assert full['completed_count'] == 4
    # 7-day window: only the 2 recent
    assert windowed['completed_count'] == 2


def test_overview_window_scopes_avg_score(student_with_mixed_history):
    windowed = analytics.student_overview(
        student_with_mixed_history, since=analytics.resolve_since('7d'),
    )
    # Recent: one 100 + one 60 → avg 80
    assert windowed['avg_score'] == 80.0


def test_overview_no_completions(student):
    """Empty state is consistent and doesn't divide by zero."""
    overview = analytics.student_overview(student, since=analytics.resolve_since('7d'))
    assert overview['completed_count'] == 0
    assert overview['all_time_completed'] == 0
    assert overview['avg_score'] == 0
    assert overview['last_completed_at'] is None


# ---------------------------------------------------------------------------
# Radar windowing
# ---------------------------------------------------------------------------

def test_radar_window_only_counts_recent_completions(student_with_mixed_history):
    full = analytics.student_path_radar(student_with_mixed_history)
    windowed = analytics.student_path_radar(
        student_with_mixed_history, since=analytics.resolve_since('7d'),
    )
    full_by_path = {r['path']: r for r in full}
    win_by_path = {r['path']: r for r in windowed}

    # Python path: 3 lifetime completions; only 2 recent
    assert full_by_path['Python']['done'] == 3
    assert win_by_path['Python']['done'] == 2
    # Math path: 1 lifetime (old), 0 recent
    assert full_by_path['Math']['done'] == 1
    assert win_by_path['Math']['done'] == 0
    # totals don't bend with window
    assert full_by_path['Python']['total'] == win_by_path['Python']['total']


# ---------------------------------------------------------------------------
# Strengths / weaknesses windowing
# ---------------------------------------------------------------------------

def test_strengths_weaknesses_drop_stale_entries(student_with_mixed_history, two_paths):
    """Old wrong answer should not stay in '需要补强' forever."""
    lessons_p1, lessons_p2 = two_paths
    full = analytics.student_strengths_and_weaknesses(student_with_mixed_history)
    windowed = analytics.student_strengths_and_weaknesses(
        student_with_mixed_history, since=analytics.resolve_since('7d'),
    )

    # Lifetime: old Math L1 (60) should appear in weak
    full_weak_titles = {w['title'] for w in full['weak']}
    assert lessons_p2[0].title in full_weak_titles

    # Window: only recent stuff. Old Math wrong drops out, recent Python wrong stays.
    win_weak_titles = {w['title'] for w in windowed['weak']}
    assert lessons_p2[0].title not in win_weak_titles
    assert lessons_p1[1].title in win_weak_titles


# ---------------------------------------------------------------------------
# Timeline days follow the range
# ---------------------------------------------------------------------------

def test_timeline_days_for_range():
    assert analytics.timeline_days_for_range('7d') == 7
    assert analytics.timeline_days_for_range('30d') == 30
    assert analytics.timeline_days_for_range('90d') == 90
    # 'all' caps at 90 to keep the chart readable
    assert analytics.timeline_days_for_range('all') == 90
    # Unknown key falls back via normalize_range -> default 30d
    assert analytics.timeline_days_for_range('bogus') == 30


def test_timeline_respects_explicit_days(student_with_mixed_history):
    short = analytics.student_activity_timeline(student_with_mixed_history, days=7)
    assert len(short) == 7
    long_ = analytics.student_activity_timeline(student_with_mixed_history, days=90)
    assert len(long_) == 90


# ---------------------------------------------------------------------------
# View integration
# ---------------------------------------------------------------------------

def _login(client, user):
    user.set_password('pw-12345')
    user.save()
    assert client.login(username=user.username, password='pw-12345')


def test_student_dashboard_default_range_is_30d(student_user, student_with_mixed_history):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('student_analytics'))
    assert resp.status_code == 200
    assert resp.context['range_key'] == '30d'
    # 30-day window: still excludes the 60-days-old completions.
    assert resp.context['overview']['completed_count'] == 2
    # Identity fields stay lifetime
    assert resp.context['overview']['all_time_completed'] == 4


def test_student_dashboard_all_range_includes_old(student_user, student_with_mixed_history):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('student_analytics') + '?range=all')
    assert resp.status_code == 200
    assert resp.context['range_key'] == 'all'
    assert resp.context['overview']['completed_count'] == 4


def test_student_dashboard_invalid_range_falls_back(student_user, student_with_mixed_history):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('student_analytics') + '?range=foo')
    assert resp.status_code == 200
    assert resp.context['range_key'] == analytics.DEFAULT_RANGE


def test_student_dashboard_timeline_days_match_range(student_user, student_with_mixed_history):
    c = Client()
    _login(c, student_user)
    resp = c.get(reverse('student_analytics') + '?range=7d')
    assert resp.context['timeline_days'] == 7
    assert len(resp.context['timeline']) == 7
