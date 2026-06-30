"""Aggregation queries powering the dashboards.

All read-only. The intent is that swapping to an OLAP store later replaces
this module's body but leaves the function signatures intact.

Performance notes:
- All heavy queries use ``aggregate`` / ``values_list`` to avoid N+1.
- The heatmap query is bounded by classroom size × assignment lessons,
  which for a 30-student class with 20 lesson-assignments is 600 rows
  — trivially fits in one fetch.
- For 10k+ students or 10+ year horizons, move time-series rollups out
  of OLTP (see ROADMAP §3 ClickHouse).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from django.db.models import Avg, Count, Max, Q
from django.utils import timezone

from apps.classroom.models import (
    Assignment,
    AssignmentSubmission,
    ClassEnrollment,
    Classroom,
)
from learning.models import (
    CoursePath,
    Lesson,
    StudentLessonProgress,
    StudentProfile,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_COMPLETED_STATUSES = (
    AssignmentSubmission.STATUS_COMPLETED,
    AssignmentSubmission.STATUS_LATE,
)

# Score below this counts as a "wrong" attempt — used as the "错题" signal
# until we have a richer per-attempt mistake model.
WRONG_ANSWER_THRESHOLD = 80


# ---------------------------------------------------------------------------
# Date-range helpers
# ---------------------------------------------------------------------------

# Range key -> days back from "now". `None` = no filter (全部).
RANGE_CHOICES = (
    ('7d', 7),
    ('30d', 30),
    ('90d', 90),
    ('all', None),
)
RANGE_LABELS = {
    '7d': '近 7 天',
    '30d': '近 30 天',
    '90d': '近 90 天',
    'all': '全部时间',
}
DEFAULT_RANGE = '30d'


def resolve_since(range_key: str) -> Optional[datetime]:
    """Map a range key (``"7d"``, ``"all"`` …) to an aware datetime or None.

    Unknown keys fall back to ``DEFAULT_RANGE``. ``"all"`` returns None,
    meaning callers should skip the time filter entirely.
    """
    days_by_key = dict(RANGE_CHOICES)
    if range_key not in days_by_key:
        range_key = DEFAULT_RANGE
    days = days_by_key[range_key]
    if days is None:
        return None
    return timezone.now() - timedelta(days=days)


def normalize_range(range_key: str) -> str:
    return range_key if range_key in dict(RANGE_CHOICES) else DEFAULT_RANGE


# ---------------------------------------------------------------------------
# Teacher / classroom analytics
# ---------------------------------------------------------------------------

def classroom_kpis(classroom: Classroom, since: Optional[datetime] = None) -> dict:
    """Headline numbers. When ``since`` is set, completion / score reflect
    only submissions completed inside the window — student / assignment
    counts stay on roster totals (those are stable identities, not events).
    """
    enrollment_count = ClassEnrollment.objects.filter(
        classroom=classroom, is_active=True,
    ).count()
    assignment_count = Assignment.objects.filter(classroom=classroom).count()

    qs = AssignmentSubmission.objects.filter(assignment__classroom=classroom)
    done_filter = Q(status__in=_COMPLETED_STATUSES)
    if since is not None:
        done_filter &= Q(submitted_at__gte=since)
    sub_stats = qs.aggregate(
        total=Count('id'),
        done=Count('id', filter=done_filter),
        avg_score=Avg('score', filter=done_filter),
    )
    total = sub_stats['total'] or 0
    done = sub_stats['done'] or 0
    completion_pct = int(done / total * 100) if total else 0
    avg_score = round(sub_stats['avg_score'] or 0, 1)
    return {
        'student_count': enrollment_count,
        'assignment_count': assignment_count,
        'submission_total': total,
        'submission_done': done,
        'completion_pct': completion_pct,
        'avg_score': avg_score,
    }


def classroom_heatmap(classroom: Classroom, since: Optional[datetime] = None) -> dict:
    """Matrix of (student, lesson) status for one classroom.

    When ``since`` is set, completions outside the window collapse to
    ``pending`` (the assignment still appears, but the cell is greyed).
    Structure is pre-computed for direct template iteration —
    ordered student rows and lesson columns plus status cells keyed by
    (student_id, lesson_id) for O(1) lookup.
    """
    enrollments = list(
        ClassEnrollment.objects.filter(classroom=classroom, is_active=True)
        .select_related('student', 'student__user')
        .order_by('student__nickname', 'student_id')
    )
    students = [e.student for e in enrollments]
    student_ids = [s.id for s in students]

    # Lessons that appear in *any* published assignment of this classroom.
    lesson_rows = (
        AssignmentSubmission.objects
        .filter(assignment__classroom=classroom)
        .values('lesson_id', 'lesson__title', 'lesson__order',
                'lesson__module__title', 'lesson__module__course_path__title')
        .distinct()
        .order_by('lesson__module__course_path__order', 'lesson__module__order', 'lesson__order')
    )
    lessons = []
    seen = set()
    for row in lesson_rows:
        lid = row['lesson_id']
        if lid in seen:
            continue
        seen.add(lid)
        lessons.append({
            'id': lid,
            'title': row['lesson__title'],
            'module': row['lesson__module__title'],
            'path': row['lesson__module__course_path__title'],
        })

    submissions = (
        AssignmentSubmission.objects
        .filter(assignment__classroom=classroom, student_id__in=student_ids)
        .values('student_id', 'lesson_id', 'status', 'score', 'submitted_at')
    )
    cells: dict[tuple[int, int], dict] = {}
    for row in submissions:
        key = (row['student_id'], row['lesson_id'])
        existing = cells.get(key)
        is_done = row['status'] in _COMPLETED_STATUSES
        if since is not None and is_done and (row['submitted_at'] is None or row['submitted_at'] < since):
            # Done, but outside the window — treat as pending for this view.
            status = AssignmentSubmission.STATUS_PENDING
            is_done = False
        else:
            status = row['status']
        # Multiple assignments may share a lesson — keep "best" status.
        if existing is None or (is_done and existing['status'] not in _COMPLETED_STATUSES):
            cells[key] = {'status': status, 'score': row['score']}

    rows = []
    for student in students:
        row = {
            'student': student,
            'cells': [
                cells.get((student.id, lesson['id']), {'status': 'missing', 'score': 0})
                for lesson in lessons
            ],
        }
        rows.append(row)

    return {'lessons': lessons, 'rows': rows, 'student_count': len(students)}


def classroom_hard_lessons(
    classroom: Classroom,
    limit: int = 8,
    since: Optional[datetime] = None,
) -> list[dict]:
    """Lessons where the class struggles most — sorted by wrong-answer rate.

    "Wrong" here means StudentLessonProgress.score < threshold among the
    class's enrolled students. Includes only lessons referenced by an
    assignment in this classroom (otherwise the signal is noise). When
    ``since`` is set, only completions inside the window are counted.
    """
    student_ids = list(
        ClassEnrollment.objects
        .filter(classroom=classroom, is_active=True)
        .values_list('student_id', flat=True)
    )
    if not student_ids:
        return []

    lesson_ids = list(
        AssignmentSubmission.objects
        .filter(assignment__classroom=classroom)
        .values_list('lesson_id', flat=True)
        .distinct()
    )
    if not lesson_ids:
        return []

    qs = StudentLessonProgress.objects.filter(
        student_id__in=student_ids, lesson_id__in=lesson_ids, is_completed=True,
    )
    if since is not None:
        qs = qs.filter(completed_at__gte=since)
    rows = qs.values('lesson_id', 'lesson__title', 'lesson__module__title').annotate(
        attempts=Count('id'),
        wrong=Count('id', filter=Q(score__lt=WRONG_ANSWER_THRESHOLD)),
        avg_score=Avg('score'),
    )
    result = []
    for row in rows:
        if not row['attempts']:
            continue
        wrong_rate = row['wrong'] / row['attempts']
        result.append({
            'lesson_id': row['lesson_id'],
            'title': row['lesson__title'],
            'module': row['lesson__module__title'],
            'attempts': row['attempts'],
            'wrong': row['wrong'],
            'wrong_rate_pct': int(round(wrong_rate * 100)),
            'avg_score': round(row['avg_score'] or 0, 1),
        })
    # Highest wrong rate first; ties broken by attempt count (more attempts = stronger signal).
    result.sort(key=lambda r: (-r['wrong_rate_pct'], -r['attempts']))
    return result[:limit]


def classroom_assignment_completion(
    classroom: Classroom,
    since: Optional[datetime] = None,
) -> list[dict]:
    """Per-assignment completion percentage — fuel for a bar chart.

    When ``since`` is set, only counts submissions completed in the window
    against the assignment's full submission total. Drops assignments
    created before the window starts when ``since`` is set, since their
    KPI under the window is misleading.
    """
    qs = Assignment.objects.filter(classroom=classroom)
    if since is not None:
        qs = qs.filter(created_at__gte=since)
    done_filter = Q(submissions__status__in=_COMPLETED_STATUSES)
    if since is not None:
        done_filter &= Q(submissions__submitted_at__gte=since)
    rows = qs.annotate(
        total=Count('submissions'),
        done=Count('submissions', filter=done_filter),
    ).order_by('-created_at')
    out = []
    for assignment in rows:
        total = assignment.total
        done = assignment.done
        pct = int(done / total * 100) if total else 0
        out.append({
            'id': assignment.id,
            'title': assignment.title,
            'total': total,
            'done': done,
            'completion_pct': pct,
        })
    return out


def classroom_student_rows(
    classroom: Classroom,
    since: Optional[datetime] = None,
) -> list[dict]:
    """Per-student completion summary — flat rows for tables / CSV.

    Each row: enrollment + done / total / completion_pct / avg_score under
    the (optional) time window.
    """
    enrollments = list(
        ClassEnrollment.objects
        .filter(classroom=classroom, is_active=True)
        .select_related('student', 'student__user')
        .order_by('student__nickname', 'student_id')
    )
    student_ids = [e.student_id for e in enrollments]
    if not student_ids:
        return []

    sub_qs = AssignmentSubmission.objects.filter(
        assignment__classroom=classroom, student_id__in=student_ids,
    )
    done_filter = Q(status__in=_COMPLETED_STATUSES)
    if since is not None:
        done_filter &= Q(submitted_at__gte=since)

    stats_rows = sub_qs.values('student_id').annotate(
        total=Count('id'),
        done=Count('id', filter=done_filter),
        avg_score=Avg('score', filter=done_filter),
    )
    stats_by_student = {r['student_id']: r for r in stats_rows}

    out = []
    for enrollment in enrollments:
        stats = stats_by_student.get(enrollment.student_id, {'total': 0, 'done': 0, 'avg_score': None})
        total = stats['total'] or 0
        done = stats['done'] or 0
        out.append({
            'enrollment': enrollment,
            'student': enrollment.student,
            'done': done,
            'total': total,
            'completion_pct': int(done / total * 100) if total else 0,
            'avg_score': round(stats['avg_score'] or 0, 1),
            'joined_at': enrollment.joined_at,
        })
    return out


# ---------------------------------------------------------------------------
# Student personal analytics
# ---------------------------------------------------------------------------

def student_path_radar(
    student: StudentProfile,
    since: Optional[datetime] = None,
) -> list[dict]:
    """Per-course-path completion ratio — radar chart input.

    When ``since`` is set, ``done`` counts only completions inside the
    window; ``total`` is always the path's lesson count. The pct is
    therefore "how much of this path you knocked out in the window".
    """
    paths = list(
        CoursePath.objects.filter(is_active=True)
        .annotate(lesson_total=Count('modules__lessons'))
        .order_by('order')
    )
    if not paths:
        return []

    qs = StudentLessonProgress.objects.filter(student=student, is_completed=True)
    if since is not None:
        qs = qs.filter(completed_at__gte=since)
    completed_rows = qs.values('lesson__module__course_path_id').annotate(done=Count('id'))
    done_by_path = {r['lesson__module__course_path_id']: r['done'] for r in completed_rows}

    return [
        {
            'path': path.title,
            'done': done_by_path.get(path.id, 0),
            'total': path.lesson_total,
            'completion_pct': (
                int(done_by_path.get(path.id, 0) / path.lesson_total * 100)
                if path.lesson_total else 0
            ),
        }
        for path in paths
    ]


def student_strengths_and_weaknesses(
    student: StudentProfile,
    limit: int = 6,
    since: Optional[datetime] = None,
) -> dict:
    """Top scoring lessons (strengths) and lowest-score completed lessons (weaknesses).

    Scope follows ``since``: when set, only completions inside the window
    are considered. A stale wrong answer from 90 days ago shouldn't keep
    a lesson in "需要补强" forever.
    """
    completed = (
        StudentLessonProgress.objects
        .filter(student=student, is_completed=True)
        .select_related('lesson', 'lesson__module', 'lesson__module__course_path')
    )
    if since is not None:
        completed = completed.filter(completed_at__gte=since)
    rows = list(completed)
    if not rows:
        return {'strong': [], 'weak': []}

    by_score_desc = sorted(rows, key=lambda r: (-r.score, r.completed_at or timezone.now()))
    by_score_asc = sorted(rows, key=lambda r: (r.score, r.completed_at or timezone.now()))

    def _serialise(row):
        return {
            'lesson_id': row.lesson_id,
            'title': row.lesson.title,
            'path': row.lesson.module.course_path.title,
            'module': row.lesson.module.title,
            'score': row.score,
        }

    return {
        'strong': [_serialise(r) for r in by_score_desc[:limit] if r.score >= WRONG_ANSWER_THRESHOLD],
        'weak': [_serialise(r) for r in by_score_asc[:limit] if r.score < WRONG_ANSWER_THRESHOLD],
    }


# Caps so "all" range doesn't render 365 bars in a small chart.
_TIMELINE_DAYS_BY_RANGE = {
    '7d': 7,
    '30d': 30,
    '90d': 90,
    'all': 90,
}


def timeline_days_for_range(range_key: str) -> int:
    return _TIMELINE_DAYS_BY_RANGE.get(normalize_range(range_key), 30)


def student_activity_timeline(student: StudentProfile, days: int = 14) -> list[dict]:
    """Daily completion count for the last `days` days, inclusive of today."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)

    rows = (
        StudentLessonProgress.objects
        .filter(student=student, is_completed=True, completed_at__date__gte=start)
        .values('completed_at__date')
        .annotate(n=Count('id'))
    )
    by_day = {r['completed_at__date']: r['n'] for r in rows}

    out = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        out.append({
            'date': day.isoformat(),
            'label': day.strftime('%m-%d'),
            'count': by_day.get(day, 0),
        })
    return out


def student_overview(
    student: StudentProfile,
    since: Optional[datetime] = None,
) -> dict:
    """Headline numbers for the personal dashboard.

    Identity fields (``total_xp`` / ``level`` / ``all_time_completed`` /
    ``all_time_completion_pct``) are always lifetime — switching the
    window must never make a student's level drop in the UI.

    Window-scoped fields (``completed_count`` / ``avg_score`` /
    ``last_completed_at``) reflect ``since``; with ``since=None`` they
    fall back to all-time (preserves prior callers).
    """
    completed = StudentLessonProgress.objects.filter(student=student, is_completed=True)

    identity = completed.aggregate(n=Count('id'))
    all_time_n = identity['n'] or 0

    if since is not None:
        windowed_qs = completed.filter(completed_at__gte=since)
    else:
        windowed_qs = completed
    win = windowed_qs.aggregate(
        n=Count('id'),
        avg=Avg('score'),
        last=Max('completed_at'),
    )
    win_n = win['n'] or 0

    total_lessons = Lesson.objects.count()
    return {
        # Identity (always lifetime)
        'total_xp': student.total_xp,
        'level': student.level,
        'total_lessons': total_lessons,
        'all_time_completed': all_time_n,
        'all_time_completion_pct': int(all_time_n / total_lessons * 100) if total_lessons else 0,
        # Window-scoped (lifetime if since is None)
        'completed_count': win_n,
        'completion_pct': int(win_n / total_lessons * 100) if total_lessons else 0,
        'avg_score': round(win['avg'] or 0, 1),
        'last_completed_at': win['last'],
    }
