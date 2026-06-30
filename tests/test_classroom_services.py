import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from apps.classroom import services
from apps.classroom.models import AssignmentSubmission, Classroom
from learning.models import CoursePath, Lesson, Module, StudentLessonProgress
from learning.services import complete_lesson_for_student, get_or_create_student


@pytest.fixture
def teacher_user(db):
    return User.objects.create_user(username='teacher_a', password='pw')


@pytest.fixture
def teacher(teacher_user):
    return services.get_or_create_teacher(
        teacher_user, display_name='Ms. A', school='Demo School', department='AI',
    )


@pytest.fixture
def student_user(db):
    return User.objects.create_user(username='student_b', password='pw')


@pytest.fixture
def student(student_user):
    return get_or_create_student(student_user)


@pytest.fixture
def lesson_pair(db):
    path = CoursePath.objects.create(title='Python', description='', order=1)
    module = Module.objects.create(course_path=path, title='M1', description='', order=1)
    l1 = Lesson.objects.create(
        module=module, title='L1', summary='', content='',
        xp_reward=50, order=1, challenge_answer='42',
    )
    l2 = Lesson.objects.create(
        module=module, title='L2', summary='', content='',
        xp_reward=50, order=2, challenge_answer='ok',
    )
    return l1, l2


# ---------------------------------------------------------------------------
# Teacher / classroom
# ---------------------------------------------------------------------------

def test_get_or_create_teacher_creates_profile(teacher_user):
    profile = services.get_or_create_teacher(teacher_user, display_name='Alice')
    assert profile.display_name == 'Alice'
    profile2 = services.get_or_create_teacher(teacher_user, display_name='Alice')
    assert profile2.id == profile.id  # idempotent


def test_create_classroom_generates_invite_code(teacher):
    classroom = services.create_classroom(teacher, name='Class 1')
    assert len(classroom.invite_code) == 8
    assert classroom.teacher_id == teacher.id


def test_list_teacher_classrooms_only_returns_own(teacher, teacher_user):
    services.create_classroom(teacher, name='Mine')
    other_user = User.objects.create_user(username='other_t', password='pw')
    other_teacher = services.get_or_create_teacher(other_user, display_name='Other')
    services.create_classroom(other_teacher, name='Theirs')
    result = list(services.list_teacher_classrooms(teacher))
    assert len(result) == 1
    assert result[0].name == 'Mine'


# ---------------------------------------------------------------------------
# Enrollment
# ---------------------------------------------------------------------------

def test_join_classroom_by_code_adds_enrollment(teacher, student):
    classroom = services.create_classroom(teacher, name='Class A')
    enrollment = services.join_classroom_by_code(student, classroom.invite_code)
    assert enrollment.classroom_id == classroom.id
    assert enrollment.student_id == student.id


def test_join_classroom_invalid_code_raises(student):
    with pytest.raises(services.EnrollmentError):
        services.join_classroom_by_code(student, 'BADCODE1')


def test_join_classroom_archived_rejected(teacher, student):
    classroom = services.create_classroom(teacher, name='Class')
    classroom.is_archived = True
    classroom.save()
    with pytest.raises(services.EnrollmentError):
        services.join_classroom_by_code(student, classroom.invite_code)


def test_join_classroom_is_idempotent(teacher, student):
    classroom = services.create_classroom(teacher, name='Class A')
    e1 = services.join_classroom_by_code(student, classroom.invite_code)
    e2 = services.join_classroom_by_code(student, classroom.invite_code)
    assert e1.id == e2.id


# ---------------------------------------------------------------------------
# Assignment + auto-grade
# ---------------------------------------------------------------------------

def test_create_assignment_materialises_submissions(teacher, student, lesson_pair):
    l1, l2 = lesson_pair
    classroom = services.create_classroom(teacher, name='Class A')
    services.join_classroom_by_code(student, classroom.invite_code)

    assignment = services.create_assignment(
        teacher=teacher,
        classroom=classroom,
        title='HW1',
        lesson_ids=[l1.id, l2.id],
    )
    submissions = AssignmentSubmission.objects.filter(assignment=assignment, student=student)
    assert submissions.count() == 2
    assert all(s.status == AssignmentSubmission.STATUS_PENDING for s in submissions)


def test_create_assignment_requires_lessons(teacher):
    classroom = services.create_classroom(teacher, name='Class A')
    with pytest.raises(ValueError):
        services.create_assignment(
            teacher=teacher, classroom=classroom, title='HW', lesson_ids=[],
        )


def test_create_assignment_other_teachers_classroom_forbidden(teacher, lesson_pair):
    other_user = User.objects.create_user(username='another_t', password='pw')
    other_teacher = services.get_or_create_teacher(other_user, display_name='Other')
    classroom = services.create_classroom(other_teacher, name='Their Class')
    with pytest.raises(PermissionError):
        services.create_assignment(
            teacher=teacher, classroom=classroom, title='HW',
            lesson_ids=[lesson_pair[0].id],
        )


def test_lesson_completion_flips_submission_to_completed(teacher, student, lesson_pair):
    l1, l2 = lesson_pair
    classroom = services.create_classroom(teacher, name='Class A')
    services.join_classroom_by_code(student, classroom.invite_code)
    services.create_assignment(
        teacher=teacher, classroom=classroom,
        title='HW1', lesson_ids=[l1.id, l2.id],
    )

    complete_lesson_for_student(student, l1, answer='42')

    submission = AssignmentSubmission.objects.get(
        student=student, lesson=l1,
    )
    assert submission.status == AssignmentSubmission.STATUS_COMPLETED
    assert submission.score == 100
    assert submission.submitted_at is not None

    other = AssignmentSubmission.objects.get(student=student, lesson=l2)
    assert other.status == AssignmentSubmission.STATUS_PENDING


def test_lesson_completion_past_due_marks_late(teacher, student, lesson_pair):
    l1, _ = lesson_pair
    classroom = services.create_classroom(teacher, name='Class A')
    services.join_classroom_by_code(student, classroom.invite_code)
    past = timezone.now() - timezone.timedelta(days=1)
    services.create_assignment(
        teacher=teacher, classroom=classroom,
        title='HW1', lesson_ids=[l1.id], due_at=past,
    )

    complete_lesson_for_student(student, l1, answer='42')

    submission = AssignmentSubmission.objects.get(student=student, lesson=l1)
    assert submission.status == AssignmentSubmission.STATUS_LATE


def test_assignment_published_after_completion_backfills_done(teacher, student, lesson_pair):
    """Student finishes a lesson, *then* a teacher publishes a matching assignment."""
    l1, _ = lesson_pair
    classroom = services.create_classroom(teacher, name='Class A')
    services.join_classroom_by_code(student, classroom.invite_code)

    # Student completes lesson before any assignment exists.
    complete_lesson_for_student(student, l1, answer='42')
    assert StudentLessonProgress.objects.filter(student=student, lesson=l1, is_completed=True).exists()

    # Teacher then publishes the assignment.
    services.create_assignment(
        teacher=teacher, classroom=classroom, title='HW1', lesson_ids=[l1.id],
    )
    submission = AssignmentSubmission.objects.get(student=student, lesson=l1)
    assert submission.status == AssignmentSubmission.STATUS_COMPLETED


def test_classroom_overview_aggregates_per_student(teacher, student, lesson_pair):
    l1, l2 = lesson_pair
    classroom = services.create_classroom(teacher, name='Class A')
    services.join_classroom_by_code(student, classroom.invite_code)
    services.create_assignment(
        teacher=teacher, classroom=classroom,
        title='HW1', lesson_ids=[l1.id, l2.id],
    )
    complete_lesson_for_student(student, l1, answer='42')

    rows = services.classroom_overview(classroom)
    assert len(rows) == 1
    assert rows[0]['student'].id == student.id
    assert rows[0]['total'] == 2
    assert rows[0]['done'] == 1
    assert rows[0]['completion_pct'] == 50
