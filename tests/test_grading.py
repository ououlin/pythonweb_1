"""Teacher grading flow: service + permissions + view."""
import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from apps.classroom import services as classroom_services
from apps.classroom.models import AssignmentSubmission
from learning.models import CoursePath, Lesson, Module
from learning.services import get_or_create_student


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def teacher_user(db):
    u = User.objects.create_user(username='gr_t', password='pw-12345', email='gr_t@example.com')
    classroom_services.get_or_create_teacher(u, display_name='Grader T')
    return u


@pytest.fixture
def other_teacher_user(db):
    u = User.objects.create_user(username='gr_other', password='pw-12345', email='other@example.com')
    classroom_services.get_or_create_teacher(u, display_name='Other')
    return u


@pytest.fixture
def student(db):
    u = User.objects.create_user(username='gr_s', password='pw-12345', email='s@example.com')
    return get_or_create_student(u)


@pytest.fixture
def lesson(db):
    path = CoursePath.objects.create(title='Python', description='', order=1)
    module = Module.objects.create(course_path=path, title='M1', description='', order=1)
    return Lesson.objects.create(
        module=module, title='L1', summary='', content='',
        xp_reward=50, order=1, challenge_answer='ok',
    )


@pytest.fixture
def submission(teacher_user, student, lesson):
    teacher = teacher_user.teacher_profile
    classroom = classroom_services.create_classroom(teacher, name='C1')
    classroom_services.join_classroom_by_code(student, classroom.invite_code)
    classroom_services.create_assignment(
        teacher=teacher, classroom=classroom, title='HW',
        lesson_ids=[lesson.id],
    )
    return AssignmentSubmission.objects.get(student=student, lesson=lesson)


def _login(client, user):
    user.set_password('pw-test-456')
    user.save()
    assert client.login(username=user.username, password='pw-test-456')


# ---------------------------------------------------------------------------
# Service layer
# ---------------------------------------------------------------------------

def test_grade_submission_saves_comment_and_audit(teacher_user, submission):
    teacher = teacher_user.teacher_profile
    classroom_services.grade_submission(
        teacher, submission,
        teacher_comment='思路清晰',
        score_override=85,
    )
    submission.refresh_from_db()
    assert submission.teacher_comment == '思路清晰'
    assert submission.score == 85
    assert submission.graded_by_id == teacher.id
    assert submission.graded_at is not None


def test_grade_submission_status_override(teacher_user, submission):
    teacher = teacher_user.teacher_profile
    assert submission.status == AssignmentSubmission.STATUS_PENDING
    classroom_services.grade_submission(
        teacher, submission,
        teacher_comment='手动判优',
        status_override=AssignmentSubmission.STATUS_COMPLETED,
    )
    submission.refresh_from_db()
    assert submission.status == AssignmentSubmission.STATUS_COMPLETED


def test_grade_submission_rejects_other_teacher(other_teacher_user, submission):
    other = other_teacher_user.teacher_profile
    with pytest.raises(classroom_services.GradingError):
        classroom_services.grade_submission(other, submission, teacher_comment='not mine')


def test_grade_submission_rejects_invalid_score(teacher_user, submission):
    teacher = teacher_user.teacher_profile
    with pytest.raises(classroom_services.GradingError):
        classroom_services.grade_submission(teacher, submission, score_override=150)


def test_grade_submission_rejects_non_int_score(teacher_user, submission):
    teacher = teacher_user.teacher_profile
    with pytest.raises(classroom_services.GradingError):
        classroom_services.grade_submission(teacher, submission, score_override='abc')


def test_grade_submission_with_empty_comment_clears(teacher_user, submission):
    """An empty comment overrides the previous comment — explicit intent."""
    teacher = teacher_user.teacher_profile
    classroom_services.grade_submission(teacher, submission, teacher_comment='第一版')
    submission.refresh_from_db()
    assert submission.teacher_comment == '第一版'

    classroom_services.grade_submission(teacher, submission, teacher_comment='')
    submission.refresh_from_db()
    assert submission.teacher_comment == ''


def test_get_submission_for_teacher_returns_only_own(teacher_user, other_teacher_user, submission):
    other = other_teacher_user.teacher_profile
    teacher = teacher_user.teacher_profile
    assert classroom_services.get_submission_for_teacher(teacher, submission.id) is not None
    assert classroom_services.get_submission_for_teacher(other, submission.id) is None


# ---------------------------------------------------------------------------
# HTTP view
# ---------------------------------------------------------------------------

def test_grade_view_renders_for_owner(teacher_user, submission):
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('grade_submission', args=[submission.id]))
    assert resp.status_code == 200
    assert '批改'.encode('utf-8') in resp.content
    # Subject student name should appear
    assert submission.student.nickname.encode('utf-8') in resp.content


def test_grade_view_rejects_other_teacher(other_teacher_user, submission):
    c = Client()
    _login(c, other_teacher_user)
    resp = c.get(reverse('grade_submission', args=[submission.id]))
    # Service returns None → view redirects to workspace; no info leak.
    assert resp.status_code == 302


def test_grade_view_rejects_student(student, submission):
    c = Client()
    # student fixture wasn't created with a password we know; reuse the helper
    student.user.set_password('pw-test-456')
    student.user.save()
    assert c.login(username=student.user.username, password='pw-test-456')
    resp = c.get(reverse('grade_submission', args=[submission.id]))
    assert resp.status_code == 403


def test_grade_view_post_saves_changes(teacher_user, submission):
    c = Client()
    _login(c, teacher_user)
    resp = c.post(reverse('grade_submission', args=[submission.id]), {
        'teacher_comment': '不错',
        'score': '90',
        'status': '',
    })
    assert resp.status_code == 302
    assert resp['Location'] == reverse('assignment_detail_teacher', args=[submission.assignment_id])
    submission.refresh_from_db()
    assert submission.teacher_comment == '不错'
    assert submission.score == 90
    assert submission.graded_at is not None


def test_grade_view_post_invalid_score_shows_error(teacher_user, submission):
    c = Client()
    _login(c, teacher_user)
    resp = c.post(reverse('grade_submission', args=[submission.id]), {
        'teacher_comment': 'x',
        'score': '999',
        'status': '',
    })
    assert resp.status_code == 200
    # Form re-renders with error
    submission.refresh_from_db()
    assert submission.teacher_comment != 'x'


def test_assignment_detail_links_to_grade_view(teacher_user, submission):
    """The teacher's assignment-detail page renders a link per submission."""
    c = Client()
    _login(c, teacher_user)
    resp = c.get(reverse('assignment_detail_teacher', args=[submission.assignment_id]))
    assert resp.status_code == 200
    grade_url = reverse('grade_submission', args=[submission.id])
    assert grade_url.encode('utf-8') in resp.content


def test_student_sees_teacher_comment_in_assignment_detail(student, submission, teacher_user):
    """Comment posted by the teacher is visible on the student's view."""
    teacher = teacher_user.teacher_profile
    classroom_services.grade_submission(teacher, submission, teacher_comment='好棒！')
    student.user.set_password('pw-test-456')
    student.user.save()
    c = Client()
    assert c.login(username=student.user.username, password='pw-test-456')
    resp = c.get(reverse('student_assignment_detail', args=[submission.assignment_id]))
    assert '好棒'.encode('utf-8') in resp.content
