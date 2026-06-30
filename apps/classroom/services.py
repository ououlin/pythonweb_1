"""Service layer — the only legal entry point for classroom business logic.

Views call services; tests target services; future DRF / Celery handlers
call services. Direct ORM writes from views are forbidden.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from learning.models import Lesson, StudentLessonProgress, StudentProfile

from .models import (
    Assignment,
    AssignmentLesson,
    AssignmentSubmission,
    ClassEnrollment,
    Classroom,
    TeacherProfile,
)


# ---------------------------------------------------------------------------
# Teacher / classroom
# ---------------------------------------------------------------------------

@transaction.atomic
def get_or_create_teacher(user, *, display_name: str = '', school: str = '', department: str = '') -> TeacherProfile:
    profile, created = TeacherProfile.objects.get_or_create(
        user=user,
        defaults={
            'display_name': display_name or user.get_full_name() or user.username,
            'school': school,
            'department': department,
        },
    )
    if not created and (display_name or school or department):
        if display_name:
            profile.display_name = display_name
        if school:
            profile.school = school
        if department:
            profile.department = department
        profile.save()
    return profile


@transaction.atomic
def create_classroom(teacher: TeacherProfile, name: str, description: str = '') -> Classroom:
    return Classroom.objects.create(
        teacher=teacher, name=name, description=description,
    )


def list_teacher_classrooms(teacher: TeacherProfile):
    return (
        Classroom.objects.filter(teacher=teacher, is_archived=False)
        .annotate(
            student_count_anno=Count('enrollments', filter=Q(enrollments__is_active=True)),
            assignment_count_anno=Count('assignments', distinct=True),
        )
    )


def get_classroom_for_teacher(teacher: TeacherProfile, classroom_id: int) -> Classroom | None:
    return (
        Classroom.objects.filter(pk=classroom_id, teacher=teacher)
        .first()
    )


# ---------------------------------------------------------------------------
# Enrollment
# ---------------------------------------------------------------------------

class EnrollmentError(Exception):
    """Raised when join_classroom can't satisfy the caller's intent."""


@transaction.atomic
def join_classroom_by_code(student: StudentProfile, invite_code: str) -> ClassEnrollment:
    code = (invite_code or '').strip().upper()
    if not code:
        raise EnrollmentError('请输入邀请码。')
    classroom = Classroom.objects.filter(invite_code=code, is_archived=False).first()
    if not classroom:
        raise EnrollmentError('邀请码无效或班级已归档。')
    enrollment, created = ClassEnrollment.objects.get_or_create(
        classroom=classroom, student=student,
        defaults={'is_active': True},
    )
    if not created and not enrollment.is_active:
        enrollment.is_active = True
        enrollment.save(update_fields=['is_active'])
    # Backfill submissions for any existing published assignments.
    for assignment in classroom.assignments.filter(is_published=True):
        _materialise_submissions(assignment, [student])
    return enrollment


def list_student_classrooms(student: StudentProfile):
    return (
        Classroom.objects.filter(
            enrollments__student=student,
            enrollments__is_active=True,
            is_archived=False,
        )
        .select_related('teacher')
    )


# ---------------------------------------------------------------------------
# Assignment
# ---------------------------------------------------------------------------

@transaction.atomic
def create_assignment(
    *,
    teacher: TeacherProfile,
    classroom: Classroom,
    title: str,
    description: str = '',
    lesson_ids: list[int],
    due_at=None,
    is_published: bool = True,
) -> Assignment:
    if classroom.teacher_id != teacher.id:
        raise PermissionError('只能在自己的班级布置作业。')
    if not lesson_ids:
        raise ValueError('至少选择一个关卡。')

    assignment = Assignment.objects.create(
        classroom=classroom,
        title=title,
        description=description,
        due_at=due_at,
        is_published=is_published,
        created_by=teacher,
    )
    lessons = list(Lesson.objects.filter(pk__in=lesson_ids))
    AssignmentLesson.objects.bulk_create([
        AssignmentLesson(assignment=assignment, lesson=lesson, order=idx + 1)
        for idx, lesson in enumerate(lessons)
    ])

    if is_published:
        students = StudentProfile.objects.filter(
            classroom_enrollments__classroom=classroom,
            classroom_enrollments__is_active=True,
        )
        _materialise_submissions(assignment, students, lessons=lessons)
    return assignment


def _materialise_submissions(assignment: Assignment, students, *, lessons=None) -> None:
    if lessons is None:
        lessons = [al.lesson for al in assignment.lessons.select_related('lesson')]
    if not lessons:
        return
    existing = set(
        AssignmentSubmission.objects
        .filter(assignment=assignment)
        .values_list('student_id', 'lesson_id')
    )
    completed_lesson_ids_by_student = _completed_lessons_map(students, [l.id for l in lessons])

    rows = []
    for student in students:
        completed_for_student = completed_lesson_ids_by_student.get(student.id, set())
        for lesson in lessons:
            key = (student.id, lesson.id)
            if key in existing:
                continue
            already_done = lesson.id in completed_for_student
            rows.append(AssignmentSubmission(
                assignment=assignment,
                student=student,
                lesson=lesson,
                status=AssignmentSubmission.STATUS_COMPLETED if already_done else AssignmentSubmission.STATUS_PENDING,
                score=100 if already_done else 0,
                submitted_at=timezone.now() if already_done else None,
            ))
    if rows:
        AssignmentSubmission.objects.bulk_create(rows)


def _completed_lessons_map(students, lesson_ids):
    if not lesson_ids:
        return {}
    rows = (
        StudentLessonProgress.objects
        .filter(student__in=students, lesson_id__in=lesson_ids, is_completed=True)
        .values_list('student_id', 'lesson_id')
    )
    out: dict[int, set] = {}
    for student_id, lesson_id in rows:
        out.setdefault(student_id, set()).add(lesson_id)
    return out


def list_assignments_for_classroom(classroom: Classroom):
    return (
        classroom.assignments
        .annotate(
            submission_total=Count('submissions'),
            submission_done=Count('submissions', filter=Q(submissions__status__in=[
                AssignmentSubmission.STATUS_COMPLETED,
                AssignmentSubmission.STATUS_LATE,
            ])),
        )
        .order_by('-created_at')
    )


def list_assignments_for_student(student: StudentProfile):
    return (
        Assignment.objects
        .filter(
            classroom__enrollments__student=student,
            classroom__enrollments__is_active=True,
            is_published=True,
        )
        .select_related('classroom', 'classroom__teacher')
        .order_by('-created_at')
        .distinct()
    )


def assignment_progress_for_student(assignment: Assignment, student: StudentProfile):
    """Return submissions for one student under one assignment.

    If submissions are missing (e.g. student joined after publish), they
    are created on the fly here.
    """
    _materialise_submissions(assignment, [student])
    return (
        assignment.submissions
        .filter(student=student)
        .select_related('lesson', 'lesson__module', 'lesson__module__course_path')
        .order_by('lesson__order')
    )


def classroom_overview(classroom: Classroom):
    """Per-student totals for the class detail dashboard."""
    enrollments = (
        classroom.enrollments
        .filter(is_active=True)
        .select_related('student', 'student__user')
    )
    student_ids = [e.student_id for e in enrollments]

    submission_rows = (
        AssignmentSubmission.objects
        .filter(assignment__classroom=classroom, student_id__in=student_ids)
        .values('student_id', 'status')
        .annotate(n=Count('id'))
    )
    per_student: dict[int, dict] = {sid: {'total': 0, 'done': 0} for sid in student_ids}
    for row in submission_rows:
        bucket = per_student[row['student_id']]
        bucket['total'] += row['n']
        if row['status'] in (AssignmentSubmission.STATUS_COMPLETED, AssignmentSubmission.STATUS_LATE):
            bucket['done'] += row['n']

    rows = []
    for enrollment in enrollments:
        stats = per_student.get(enrollment.student_id, {'total': 0, 'done': 0})
        completion = int(stats['done'] / stats['total'] * 100) if stats['total'] else 0
        rows.append({
            'enrollment': enrollment,
            'student': enrollment.student,
            'done': stats['done'],
            'total': stats['total'],
            'completion_pct': completion,
        })
    return rows


# ---------------------------------------------------------------------------
# Teacher grading
# ---------------------------------------------------------------------------

class GradingError(Exception):
    """Raised when grading can't proceed (permissions, bad input)."""


def get_submission_for_teacher(teacher: TeacherProfile, submission_id: int):
    """Fetch a submission only if it belongs to a class this teacher owns.

    Returns ``None`` (not raises) on miss — keeps view logic clean for
    "404 or redirect" decisions, and avoids leaking submission-id existence
    to other teachers.
    """
    return (
        AssignmentSubmission.objects
        .select_related(
            'assignment', 'assignment__classroom',
            'student', 'student__user', 'lesson',
        )
        .filter(pk=submission_id, assignment__classroom__teacher=teacher)
        .first()
    )


@transaction.atomic
def grade_submission(
    teacher: TeacherProfile,
    submission: AssignmentSubmission,
    *,
    teacher_comment: str = '',
    score_override=None,
    status_override: str | None = None,
) -> AssignmentSubmission:
    """Persist a teacher's grade on a single submission.

    Authoritative path for *manual* grading. The auto-grade signal handler
    runs independently — if a teacher manually grades a still-pending
    submission, we stamp it as completed/late based on caller intent.

    Raises ``GradingError`` on permission violation or invalid input.
    """
    if submission.assignment.classroom.teacher_id != teacher.id:
        raise GradingError('只能批改自己班级的作业。')

    if score_override is not None:
        try:
            score = int(score_override)
        except (TypeError, ValueError) as exc:
            raise GradingError('得分必须是整数。') from exc
        if not 0 <= score <= 100:
            raise GradingError('得分需在 0 到 100 之间。')
        submission.score = score

    submission.teacher_comment = teacher_comment or ''

    if status_override and status_override in dict(AssignmentSubmission.STATUS_CHOICES):
        submission.status = status_override

    submission.graded_by = teacher
    submission.graded_at = timezone.now()
    submission.save(update_fields=[
        'score', 'teacher_comment', 'status', 'graded_by', 'graded_at',
    ])
    return submission


# ---------------------------------------------------------------------------
# Auto-grade hook
# ---------------------------------------------------------------------------

@transaction.atomic
def auto_grade_lesson_completion(student: StudentProfile, lesson: Lesson, score: int) -> int:
    """When a student completes a lesson, flip matching assignment submissions.

    Returns the number of submissions updated. Idempotent: re-running has
    no effect on already-completed submissions.
    """
    now = timezone.now()
    updated = 0
    submissions = (
        AssignmentSubmission.objects
        .select_related('assignment')
        .filter(
            student=student,
            lesson=lesson,
            status=AssignmentSubmission.STATUS_PENDING,
            assignment__is_published=True,
        )
        .select_for_update()
    )
    for submission in submissions:
        assignment = submission.assignment
        is_late = bool(assignment.due_at and assignment.due_at < now)
        submission.status = AssignmentSubmission.STATUS_LATE if is_late else AssignmentSubmission.STATUS_COMPLETED
        submission.score = score
        submission.submitted_at = now
        submission.save(update_fields=['status', 'score', 'submitted_at'])
        updated += 1
    return updated
