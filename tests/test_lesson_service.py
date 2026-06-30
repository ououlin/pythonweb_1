import pytest

from learning.services import complete_lesson_for_student


@pytest.mark.django_db
def test_complete_lesson_correct_answer_grants_full_xp(student, lesson):
    progress, _badges, created = complete_lesson_for_student(student, lesson, answer='2')
    assert created is True
    assert progress.is_completed is True
    assert progress.score == 100
    student.refresh_from_db()
    assert student.total_xp == lesson.xp_reward


@pytest.mark.django_db
def test_complete_lesson_wrong_answer_scores_partial(student, lesson):
    progress, _badges, created = complete_lesson_for_student(student, lesson, answer='wrong')
    assert created is True
    assert progress.score == 60


@pytest.mark.django_db
def test_complete_lesson_idempotent(student, lesson):
    complete_lesson_for_student(student, lesson, answer='2')
    progress, _badges, created = complete_lesson_for_student(student, lesson, answer='2')
    assert created is False
    student.refresh_from_db()
    assert student.total_xp == lesson.xp_reward  # not double-counted


@pytest.mark.django_db
def test_gain_xp_updates_level(student):
    student.gain_xp(450)
    student.refresh_from_db()
    assert student.total_xp == 450
    assert student.level >= 3  # 200 XP per level
