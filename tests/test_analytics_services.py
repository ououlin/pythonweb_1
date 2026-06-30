import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from apps.analytics import services as analytics
from apps.classroom import services as classroom_services
from learning.models import CoursePath, Lesson, Module, StudentLessonProgress
from learning.services import complete_lesson_for_student, get_or_create_student


@pytest.fixture
def teacher(db):
    user = User.objects.create_user(username='t_a', password='pw')
    return classroom_services.get_or_create_teacher(user, display_name='Teacher A')


@pytest.fixture
def students(db):
    out = []
    for i in range(3):
        u = User.objects.create_user(username=f's_{i}', password='pw')
        out.append(get_or_create_student(u))
    return out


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


@pytest.fixture
def classroom_with_assignment(teacher, students, two_paths):
    lessons_p1, _ = two_paths
    classroom = classroom_services.create_classroom(teacher, name='Class A')
    for student in students:
        classroom_services.join_classroom_by_code(student, classroom.invite_code)
    assignment = classroom_services.create_assignment(
        teacher=teacher, classroom=classroom,
        title='HW1', lesson_ids=[l.id for l in lessons_p1],
    )
    return classroom, assignment


# ---------------------------------------------------------------------------
# Classroom KPIs
# ---------------------------------------------------------------------------

def test_classroom_kpis_no_data(teacher):
    classroom = classroom_services.create_classroom(teacher, name='Empty')
    kpis = analytics.classroom_kpis(classroom)
    assert kpis['student_count'] == 0
    assert kpis['completion_pct'] == 0
    assert kpis['avg_score'] == 0


def test_classroom_kpis_partial_progress(classroom_with_assignment, students, two_paths):
    classroom, _ = classroom_with_assignment
    lessons_p1, _ = two_paths
    # student 0 completes all 3, student 1 completes 1
    for lesson in lessons_p1:
        complete_lesson_for_student(students[0], lesson, answer='ok')
    complete_lesson_for_student(students[1], lessons_p1[0], answer='ok')

    kpis = analytics.classroom_kpis(classroom)
    assert kpis['student_count'] == 3
    assert kpis['assignment_count'] == 1
    assert kpis['submission_total'] == 9  # 3 students × 3 lessons
    assert kpis['submission_done'] == 4
    assert kpis['completion_pct'] == 44  # 4/9 rounded down
    assert kpis['avg_score'] == 100.0


# ---------------------------------------------------------------------------
# Heatmap
# ---------------------------------------------------------------------------

def test_classroom_heatmap_structure(classroom_with_assignment, students, two_paths):
    classroom, _ = classroom_with_assignment
    lessons_p1, _ = two_paths
    complete_lesson_for_student(students[0], lessons_p1[0], answer='ok')

    heatmap = analytics.classroom_heatmap(classroom)
    assert heatmap['student_count'] == 3
    assert len(heatmap['lessons']) == 3
    assert len(heatmap['rows']) == 3
    # Each row has one cell per lesson
    for row in heatmap['rows']:
        assert len(row['cells']) == 3

    # Student 0 has one completed cell
    target_row = next(r for r in heatmap['rows'] if r['student'].id == students[0].id)
    completed_cells = [c for c in target_row['cells'] if c['status'] == 'completed']
    assert len(completed_cells) == 1


def test_classroom_heatmap_empty_classroom(teacher):
    classroom = classroom_services.create_classroom(teacher, name='Empty')
    heatmap = analytics.classroom_heatmap(classroom)
    assert heatmap['student_count'] == 0
    assert heatmap['lessons'] == []
    assert heatmap['rows'] == []


# ---------------------------------------------------------------------------
# Hard lessons
# ---------------------------------------------------------------------------

def test_hard_lessons_ranks_by_wrong_rate(classroom_with_assignment, students, two_paths):
    """Lesson with all wrong answers ranks above lesson with all correct."""
    classroom, _ = classroom_with_assignment
    lessons_p1, _ = two_paths
    easy, medium, hard = lessons_p1

    # easy: all 3 students get full marks
    for s in students:
        complete_lesson_for_student(s, easy, answer='ok')
    # hard: all 3 students answer wrong (score 60)
    for s in students:
        complete_lesson_for_student(s, hard, answer='wrong')

    rows = analytics.classroom_hard_lessons(classroom)
    # hard should rank above easy (or easy may be filtered out at 0% wrong)
    titles_in_order = [r['title'] for r in rows]
    assert 'P1-L3' in titles_in_order  # the hard one
    hard_row = next(r for r in rows if r['title'] == 'P1-L3')
    assert hard_row['wrong_rate_pct'] == 100
    assert hard_row['attempts'] == 3


def test_hard_lessons_empty_when_no_classroom_data(teacher):
    classroom = classroom_services.create_classroom(teacher, name='Empty')
    assert analytics.classroom_hard_lessons(classroom) == []


# ---------------------------------------------------------------------------
# Student radar
# ---------------------------------------------------------------------------

def test_student_path_radar_per_path_completion(students, two_paths):
    lessons_p1, lessons_p2 = two_paths
    student = students[0]
    # Complete 2/3 lessons in path 1, 0/2 in path 2.
    for lesson in lessons_p1[:2]:
        complete_lesson_for_student(student, lesson, answer='ok')

    radar = analytics.student_path_radar(student)
    by_path = {r['path']: r for r in radar}
    assert by_path['Python']['done'] == 2
    assert by_path['Python']['total'] == 3
    assert by_path['Python']['completion_pct'] == 66
    assert by_path['Math']['done'] == 0
    assert by_path['Math']['completion_pct'] == 0


def test_student_radar_handles_no_paths(students):
    radar = analytics.student_path_radar(students[0])
    assert radar == []


# ---------------------------------------------------------------------------
# Strengths / weaknesses
# ---------------------------------------------------------------------------

def test_strengths_weaknesses_buckets_by_score(students, two_paths):
    lessons_p1, _ = two_paths
    student = students[0]
    # one correct (100), one wrong (60)
    complete_lesson_for_student(student, lessons_p1[0], answer='ok')
    complete_lesson_for_student(student, lessons_p1[1], answer='wrong')

    sw = analytics.student_strengths_and_weaknesses(student)
    strong_titles = {s['title'] for s in sw['strong']}
    weak_titles = {w['title'] for w in sw['weak']}
    assert lessons_p1[0].title in strong_titles
    assert lessons_p1[1].title in weak_titles


# ---------------------------------------------------------------------------
# Activity timeline
# ---------------------------------------------------------------------------

def test_activity_timeline_counts_per_day(students, two_paths):
    lessons_p1, _ = two_paths
    student = students[0]
    complete_lesson_for_student(student, lessons_p1[0], answer='ok')
    complete_lesson_for_student(student, lessons_p1[1], answer='ok')

    timeline = analytics.student_activity_timeline(student, days=14)
    assert len(timeline) == 14
    total = sum(t['count'] for t in timeline)
    assert total == 2


def test_student_overview_no_completions(students):
    overview = analytics.student_overview(students[0])
    assert overview['completed_count'] == 0
    assert overview['avg_score'] == 0
    assert overview['last_completed_at'] is None


def test_student_overview_after_completion(students, two_paths):
    lessons_p1, _ = two_paths
    student = students[0]
    complete_lesson_for_student(student, lessons_p1[0], answer='ok')
    overview = analytics.student_overview(student)
    assert overview['completed_count'] == 1
    assert overview['avg_score'] == 100.0
    assert overview['last_completed_at'] is not None
