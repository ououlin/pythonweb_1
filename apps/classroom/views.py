from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import get_object_or_404, redirect, render

from learning.services import get_or_create_student

from . import services
from .forms import AssignmentForm, ClassroomForm, GradeSubmissionForm, JoinClassroomForm, TeacherRegisterForm
from .models import Assignment, AssignmentSubmission, Classroom
from .roles import get_teacher, teacher_required


# ---------------------------------------------------------------------------
# Teacher onboarding
# ---------------------------------------------------------------------------

from apps.accounts.ratelimit import limit as ratelimit


@ratelimit(rules=[{'key': 'ip', 'rate': '3/m'}], redirect_to='teacher_register')
def teacher_register(request):
    if request.method == 'POST':
        form = TeacherRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            _send_welcome_verification(request, user)
            messages.success(request, '教师账号创建成功，欢迎使用 Liou 教师工作台。')
            return redirect('teacher_workspace')
    else:
        form = TeacherRegisterForm()
    return render(request, 'classroom/teacher_register.html', {'form': form})


def _send_welcome_verification(request, user):
    from apps.accounts import services as account_services
    try:
        result = account_services.send_verification_email(user)
    except account_services.CooldownError:
        return
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception('teacher verification email send failed for user=%s', user.pk)
        messages.warning(request, '注册成功，但验证邮件发送失败，可稍后在工作台重新发送。')
        return
    if result.sent:
        messages.info(request, f'已向 {user.email} 发送验证邮件，请尽快查收。')


# ---------------------------------------------------------------------------
# Teacher workspace
# ---------------------------------------------------------------------------

@teacher_required
def teacher_workspace(request):
    teacher = get_teacher(request.user)
    classrooms = list(services.list_teacher_classrooms(teacher))
    return render(request, 'classroom/teacher_workspace.html', {
        'teacher': teacher,
        'classrooms': classrooms,
    })


@teacher_required
def classroom_create(request):
    teacher = get_teacher(request.user)
    if request.method == 'POST':
        form = ClassroomForm(request.POST)
        if form.is_valid():
            classroom = services.create_classroom(
                teacher,
                name=form.cleaned_data['name'],
                description=form.cleaned_data.get('description', ''),
            )
            messages.success(request, f'班级 “{classroom.name}” 创建成功，邀请码：{classroom.invite_code}')
            return redirect('classroom_detail', classroom_id=classroom.id)
    else:
        form = ClassroomForm()
    return render(request, 'classroom/classroom_form.html', {'form': form, 'action': '新建'})


@teacher_required
def classroom_detail(request, classroom_id):
    teacher = get_teacher(request.user)
    classroom = services.get_classroom_for_teacher(teacher, classroom_id)
    if not classroom:
        messages.error(request, '班级不存在或无权访问。')
        return redirect('teacher_workspace')
    overview = services.classroom_overview(classroom)
    assignments = list(services.list_assignments_for_classroom(classroom))
    return render(request, 'classroom/classroom_detail.html', {
        'classroom': classroom,
        'overview': overview,
        'assignments': assignments,
    })


@teacher_required
def classroom_regenerate_code(request, classroom_id):
    teacher = get_teacher(request.user)
    classroom = services.get_classroom_for_teacher(teacher, classroom_id)
    if not classroom:
        messages.error(request, '班级不存在或无权访问。')
        return redirect('teacher_workspace')
    if request.method == 'POST':
        new_code = classroom.regenerate_invite_code()
        messages.success(request, f'已生成新邀请码：{new_code}')
    return redirect('classroom_detail', classroom_id=classroom.id)


# ---------------------------------------------------------------------------
# Assignment management
# ---------------------------------------------------------------------------

@teacher_required
def assignment_create(request, classroom_id):
    teacher = get_teacher(request.user)
    classroom = services.get_classroom_for_teacher(teacher, classroom_id)
    if not classroom:
        messages.error(request, '班级不存在或无权访问。')
        return redirect('teacher_workspace')

    if request.method == 'POST':
        form = AssignmentForm(request.POST)
        if form.is_valid():
            try:
                assignment = services.create_assignment(
                    teacher=teacher,
                    classroom=classroom,
                    title=form.cleaned_data['title'],
                    description=form.cleaned_data.get('description', ''),
                    lesson_ids=[lesson.id for lesson in form.cleaned_data['lesson_ids']],
                    due_at=form.cleaned_data.get('due_at'),
                    is_published=form.cleaned_data.get('is_published', True),
                )
            except (ValueError, PermissionError) as exc:
                messages.error(request, str(exc))
                return render(request, 'classroom/assignment_form.html', {
                    'form': form, 'classroom': classroom,
                })
            messages.success(request, f'作业 “{assignment.title}” 已创建。')
            return redirect('assignment_detail_teacher', assignment_id=assignment.id)
    else:
        form = AssignmentForm()
    return render(request, 'classroom/assignment_form.html', {
        'form': form, 'classroom': classroom,
    })


@teacher_required
def assignment_detail_teacher(request, assignment_id):
    teacher = get_teacher(request.user)
    assignment = get_object_or_404(
        Assignment.objects.select_related('classroom', 'classroom__teacher'),
        pk=assignment_id, classroom__teacher=teacher,
    )
    submissions = (
        AssignmentSubmission.objects
        .filter(assignment=assignment)
        .select_related('student', 'student__user', 'lesson')
        .order_by('student__nickname', 'lesson__order')
    )
    by_student: dict[int, dict] = {}
    for submission in submissions:
        bucket = by_student.setdefault(submission.student_id, {
            'student': submission.student,
            'rows': [],
            'done': 0,
            'total': 0,
        })
        bucket['rows'].append(submission)
        bucket['total'] += 1
        if submission.status in (AssignmentSubmission.STATUS_COMPLETED, AssignmentSubmission.STATUS_LATE):
            bucket['done'] += 1

    rows = []
    for bucket in by_student.values():
        completion = int(bucket['done'] / bucket['total'] * 100) if bucket['total'] else 0
        rows.append({**bucket, 'completion_pct': completion})

    return render(request, 'classroom/assignment_detail_teacher.html', {
        'assignment': assignment,
        'classroom': assignment.classroom,
        'rows': rows,
        'lesson_count': assignment.lesson_count,
    })


@teacher_required
def grade_submission(request, submission_id):
    teacher = get_teacher(request.user)
    submission = services.get_submission_for_teacher(teacher, submission_id)
    if submission is None:
        messages.error(request, '作业提交不存在或无权访问。')
        return redirect('teacher_workspace')

    if request.method == 'POST':
        form = GradeSubmissionForm(request.POST)
        if form.is_valid():
            try:
                services.grade_submission(
                    teacher, submission,
                    teacher_comment=form.cleaned_data.get('teacher_comment', ''),
                    score_override=form.cleaned_data.get('score'),
                    status_override=form.cleaned_data.get('status') or None,
                )
            except services.GradingError as exc:
                messages.error(request, str(exc))
                return render(request, 'classroom/grade_submission.html', {
                    'submission': submission, 'form': form,
                })
            messages.success(request, '已保存批改。')
            return redirect('assignment_detail_teacher', assignment_id=submission.assignment_id)
    else:
        form = GradeSubmissionForm(initial={
            'teacher_comment': submission.teacher_comment,
            'score': submission.score if submission.graded_at else None,
        })
    return render(request, 'classroom/grade_submission.html', {
        'submission': submission, 'form': form,
    })


# ---------------------------------------------------------------------------
# Student side
# ---------------------------------------------------------------------------

def student_classrooms(request):
    if not request.user.is_authenticated:
        return redirect('login')
    student = get_or_create_student(request.user)
    classrooms = list(services.list_student_classrooms(student))
    join_form = JoinClassroomForm()
    return render(request, 'classroom/student_classrooms.html', {
        'classrooms': classrooms,
        'join_form': join_form,
    })


def student_join_classroom(request):
    if not request.user.is_authenticated:
        return redirect('login')
    student = get_or_create_student(request.user)
    if request.method == 'POST':
        form = JoinClassroomForm(request.POST)
        if form.is_valid():
            try:
                enrollment = services.join_classroom_by_code(
                    student, form.cleaned_data['invite_code'],
                )
            except services.EnrollmentError as exc:
                messages.error(request, str(exc))
                return redirect('student_classrooms')
            messages.success(request, f'已加入班级：{enrollment.classroom.name}')
    return redirect('student_classrooms')


def student_assignments(request):
    if not request.user.is_authenticated:
        return redirect('login')
    student = get_or_create_student(request.user)
    assignments = list(services.list_assignments_for_student(student))
    # Attach per-assignment completion stats.
    rows = []
    for assignment in assignments:
        submissions = list(services.assignment_progress_for_student(assignment, student))
        total = len(submissions)
        done = sum(
            1 for s in submissions
            if s.status in (AssignmentSubmission.STATUS_COMPLETED, AssignmentSubmission.STATUS_LATE)
        )
        rows.append({
            'assignment': assignment,
            'submissions': submissions,
            'total': total,
            'done': done,
            'completion_pct': int(done / total * 100) if total else 0,
        })
    return render(request, 'classroom/student_assignments.html', {'rows': rows})


def student_assignment_detail(request, assignment_id):
    if not request.user.is_authenticated:
        return redirect('login')
    student = get_or_create_student(request.user)
    assignment = get_object_or_404(
        Assignment.objects
        .select_related('classroom', 'classroom__teacher')
        .filter(
            is_published=True,
            classroom__enrollments__student=student,
            classroom__enrollments__is_active=True,
        ),
        pk=assignment_id,
    )
    submissions = list(services.assignment_progress_for_student(assignment, student))
    total = len(submissions)
    done = sum(
        1 for s in submissions
        if s.status in (AssignmentSubmission.STATUS_COMPLETED, AssignmentSubmission.STATUS_LATE)
    )
    return render(request, 'classroom/student_assignment_detail.html', {
        'assignment': assignment,
        'submissions': submissions,
        'total': total,
        'done': done,
        'completion_pct': int(done / total * 100) if total else 0,
    })
