import json

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .forms import DungeonItemUseForm, DungeonSkillForm, LessonCompletionForm, ProfileForm, StudentRegisterForm
from .models import (
    BattleLog,
    CoursePath,
    Dungeon,
    DungeonChest,
    DungeonItem,
    DungeonStage,
    Lesson,
    Module,
    StudentDungeonItem,
    StudentDungeonProgress,
    StudentLessonProgress,
    StudentProfile,
    StudentSkill,
)
from .services import (
    complete_dungeon_stage as service_complete_dungeon_stage,
    complete_lesson_for_student,
    enter_dungeon as service_enter_dungeon,
    get_dashboard_context,
    get_or_create_student,
    grant_demo_items,
    open_dungeon_chest,
    submit_game_result,
    use_dungeon_item,
)
from apps.accounts.ratelimit import limit as ratelimit


CORE_DUNGEON_LIMIT = 3
CORE_PATH_LIMIT = 5
CORE_LESSON_LIMIT = 6


# ---------------------------------------------------------------------------
# 公共页面
# ---------------------------------------------------------------------------

def home(request):
    paths = (
        CoursePath.objects.filter(is_active=True)
        .annotate(module_count=Count('modules'))
        .prefetch_related('modules')[:CORE_PATH_LIMIT]
    )
    dungeons = (
        Dungeon.objects.filter(is_active=True)
        .prefetch_related('stages', 'chests')[:CORE_DUNGEON_LIMIT]
    )
    top_students = StudentProfile.objects.order_by('-total_xp', '-level')[:5]
    return render(request, 'learning/home.html', {
        'paths': paths, 'dungeons': dungeons, 'top_students': top_students,
    })


@ratelimit(rules=[{'key': 'ip', 'rate': '3/m'}], redirect_to='register')
def register(request):
    if request.method == 'POST':
        form = StudentRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            student = get_or_create_student(user)
            grant_demo_items(student)
            _send_welcome_verification(request, user)
            messages.success(request, '注册成功，欢迎开启 AI 学习之旅！')
            return redirect('dashboard')
    else:
        form = StudentRegisterForm()
    return render(request, 'learning/register.html', {'form': form})


def _send_welcome_verification(request, user):
    """Best-effort send of the verification email after register.

    Failure (SMTP down, etc.) must NOT block account creation — we log it
    and let the user resend from the dashboard banner.
    """
    from apps.accounts import services as account_services
    try:
        result = account_services.send_verification_email(user)
    except account_services.CooldownError:
        return
    except Exception:  # noqa: BLE001 — never let mail break onboarding
        import logging
        logging.getLogger(__name__).exception('verification email send failed for user=%s', user.pk)
        messages.warning(request, '注册成功，但验证邮件发送失败，可稍后在面板重新发送。')
        return
    if result.sent:
        messages.info(request, f'已向 {user.email} 发送验证邮件，请尽快查收。')


@login_required
def dashboard(request):
    student = get_or_create_student(request.user)
    context = get_dashboard_context(student)
    context['student'] = student
    context['dungeons'] = Dungeon.objects.filter(is_active=True).order_by('order')[:CORE_DUNGEON_LIMIT]
    context['completed_dungeon_count'] = StudentDungeonProgress.objects.filter(
        student=student, is_completed=True,
    ).count()
    context['items'] = StudentDungeonItem.objects.select_related('item').filter(student=student)
    return render(request, 'learning/dashboard.html', context)


# ---------------------------------------------------------------------------
# 课程
# ---------------------------------------------------------------------------

def path_list(request):
    paths = (
        CoursePath.objects.filter(is_active=True)
        .annotate(module_count=Count('modules'))
        .prefetch_related('modules')
    )
    return render(request, 'learning/path_list.html', {'paths': paths})


def path_detail(request, path_id):
    course_path = get_object_or_404(
        CoursePath.objects.prefetch_related(
            Prefetch('modules', queryset=Module.objects.prefetch_related('lessons'))
        ),
        pk=path_id, is_active=True,
    )
    student = get_or_create_student(request.user) if request.user.is_authenticated else None
    completed_ids = set()
    if student:
        completed_ids = set(
            student.lesson_progress.filter(is_completed=True).values_list('lesson_id', flat=True)
        )
    return render(request, 'learning/path_detail.html', {
        'course_path': course_path, 'student': student, 'completed_ids': completed_ids,
    })


@login_required
def lesson_detail(request, lesson_id):
    lesson = get_object_or_404(
        Lesson.objects.select_related('module', 'module__course_path'), pk=lesson_id,
    )
    student = get_or_create_student(request.user)
    progress, _ = StudentLessonProgress.objects.get_or_create(student=student, lesson=lesson)
    form = LessonCompletionForm()
    return render(request, 'learning/lesson_detail.html', {
        'lesson': lesson, 'progress': progress, 'form': form,
    })


@login_required
def complete_lesson(request, lesson_id):
    lesson = get_object_or_404(
        Lesson.objects.select_related('module', 'module__course_path'), pk=lesson_id,
    )
    student = get_or_create_student(request.user)
    if request.method != 'POST':
        return redirect('lesson_detail', lesson_id=lesson.id)
    form = LessonCompletionForm(request.POST)
    if not form.is_valid():
        messages.error(request, '答案格式不正确，请重新提交。')
        return redirect('lesson_detail', lesson_id=lesson.id)
    progress, new_badges, created = complete_lesson_for_student(
        student, lesson, form.cleaned_data['answer'],
    )
    if not created:
        messages.info(request, '该关卡已完成，无需重复提交。')
        return redirect('lesson_detail', lesson_id=lesson.id)
    messages.success(request, f'关卡完成！获得 {lesson.xp_reward} XP，得分 {progress.score} 分。')
    for student_badge in new_badges:
        messages.info(request, f'解锁新徽章：{student_badge.badge.name}')
    return redirect('lesson_detail', lesson_id=lesson.id)


# ---------------------------------------------------------------------------
# 副本
# ---------------------------------------------------------------------------

def dungeon_list(request):
    dungeons = (
        Dungeon.objects.filter(is_active=True)
        .prefetch_related('stages', 'chests')[:CORE_DUNGEON_LIMIT]
    )
    dungeon_cards = []
    for dungeon in dungeons:
        stages = list(dungeon.stages.all())
        chests = list(dungeon.chests.all())
        boss = stages[-1] if stages else None
        dungeon_cards.append({
            'dungeon': dungeon,
            'stage_count': len(stages),
            'boss': boss,
            'chest_count': len(chests),
            'map_nodes': [
                {'type': 'start', 'label': '起点'},
                *[{'type': 'stage', 'label': s.title, 'monster': s.monster_name, 'hp': s.monster_hp}
                  for s in stages[:-1]],
                {'type': 'boss', 'label': boss.title if boss else '终极 Boss',
                 'monster': boss.monster_name if boss else 'Boss',
                 'hp': boss.monster_hp if boss else 0},
                *[{'type': 'chest', 'label': c.name} for c in chests],
            ],
        })
    return render(request, 'learning/dungeon_list.html', {'dungeon_cards': dungeon_cards})


@login_required
def dungeon_detail(request, dungeon_id):
    dungeon = get_object_or_404(
        Dungeon.objects.prefetch_related('stages', 'chests'),
        pk=dungeon_id, is_active=True,
    )
    student = get_or_create_student(request.user)
    progress, stage, _ = service_enter_dungeon(student, dungeon)
    stage_forms = {s.id: DungeonSkillForm(prefix=str(s.id)) for s in dungeon.stages.all()}
    item_form = DungeonItemUseForm()
    stages = list(dungeon.stages.all())
    stage_status = []
    for idx, s in enumerate(stages):
        if idx < progress.current_stage_index:
            state = 'done'
        elif idx == progress.current_stage_index and not progress.is_completed:
            state = 'active'
        else:
            state = 'locked'
        stage_status.append({'stage': s, 'state': state})

    battle_logs = (
        BattleLog.objects.filter(student=student, dungeon=dungeon)
        .order_by('-timestamp')[:20]
    )
    student_skills = StudentSkill.objects.select_related('skill').filter(student=student)

    return render(request, 'learning/dungeon_detail.html', {
        'dungeon': dungeon,
        'progress': progress,
        'stage': stage,
        'completed': progress.is_completed,
        'stages': stages,
        'stage_forms': stage_forms,
        'item_form': item_form,
        'items': StudentDungeonItem.objects.select_related('item').filter(student=student),
        'chests': dungeon.chests.all(),
        'stage_status': stage_status,
        'battle_logs': battle_logs,
        'student_skills': student_skills,
    })


@login_required
def enter_dungeon(request, dungeon_id):
    dungeon = get_object_or_404(Dungeon, pk=dungeon_id, is_active=True)
    student = get_or_create_student(request.user)
    progress, stage, _ = service_enter_dungeon(student, dungeon)
    if stage is None:
        messages.info(request, '这个副本还没有设置关卡。')
        return redirect('dungeon_list')
    return redirect('dungeon_detail', dungeon_id=dungeon.id)


@login_required
def complete_dungeon_stage(request, dungeon_id, stage_id):
    dungeon = get_object_or_404(
        Dungeon.objects.prefetch_related('stages'), pk=dungeon_id, is_active=True,
    )
    stage = get_object_or_404(DungeonStage, pk=stage_id, dungeon=dungeon)
    student = get_or_create_student(request.user)
    if request.method == 'POST':
        form = DungeonSkillForm(request.POST, prefix=str(stage.id))
        if form.is_valid():
            progress, done, badges, info = service_complete_dungeon_stage(
                student, dungeon, stage,
                form.cleaned_data['answer'], form.cleaned_data.get('skill'),
            )
            if done:
                if progress.is_completed:
                    messages.success(request, f'副本通关！{info}，获得副本奖励。')
                    for student_badge in badges:
                        messages.info(request, f'副本奖励徽章：{student_badge.badge.name}')
                else:
                    messages.success(request, f'阶段通过，{info}，继续下一关。')
            else:
                messages.warning(request, info)
    return redirect('dungeon_detail', dungeon_id=dungeon.id)


# ---------------------------------------------------------------------------
# 副本 — 动态小游戏 JSON 端点
# ---------------------------------------------------------------------------

def _stage_payload(stage):
    """把 DungeonStage 序列化成前端需要的最小字段集。"""
    if stage is None:
        return None
    return {
        'id': stage.id,
        'title': stage.title,
        'description': stage.description,
        'task_type': stage.task_type,
        'game_type_label': stage.game_type_label,
        'monster_name': stage.monster_name,
        'monster_icon': stage.monster_icon,
        'monster_color': stage.monster_color,
        'monster_hp': stage.monster_hp,
        'monster_attack': stage.monster_attack,
        'is_boss': stage.is_boss,
        'special_ability': stage.special_ability,
        'hint': stage.hint,
        'target_answer': stage.target_answer,
        'game_config': stage.game_config_dict,
    }


def _outcome_payload(outcome, dungeon):
    """战斗回合 outcome → 前端 JSON。"""
    progress = outcome.progress
    stages = list(dungeon.stages.all())

    next_stage = None
    if outcome.success and not outcome.dungeon_completed:
        idx = progress.current_stage_index
        if 0 <= idx < len(stages):
            next_stage = stages[idx]

    return {
        'success': outcome.success,
        'message': outcome.message,
        'is_completed': outcome.dungeon_completed,
        'defeated': outcome.defeated,
        'advanced': outcome.advanced,
        # 战斗细节
        'damage_dealt': outcome.damage_dealt,
        'damage_taken': outcome.damage_taken,
        'shield_absorbed': outcome.shield_absorbed,
        'xp_gained': outcome.xp_gained,
        'multiplier': outcome.multiplier,
        'is_weakness': outcome.is_weakness,
        'skill_name': outcome.skill_name,
        'random_event': outcome.random_event,
        'fresh_logs': outcome.fresh_logs,
        # 玩家状态
        'hp': progress.hp,
        'max_hp': progress.max_hp,
        'skill_energy': progress.skill_energy,
        'shield': progress.shield,
        'combo_count': progress.combo_count,
        'current_stage_index': progress.current_stage_index,
        'score': progress.score,
        'turn_count': progress.turn_count,
        'total_stages': len(stages),
        # 下一阶段（用于无刷新切关）
        'next_stage': _stage_payload(next_stage),
        'badges': [{'name': b.badge.name, 'icon': b.badge.icon} for b in outcome.badges],
    }


@login_required
def submit_game_result_view(request, dungeon_id, stage_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '仅支持 POST 请求'}, status=405)
    dungeon = get_object_or_404(
        Dungeon.objects.prefetch_related('stages'), pk=dungeon_id, is_active=True,
    )
    stage = get_object_or_404(DungeonStage, pk=stage_id, dungeon=dungeon)
    student = get_or_create_student(request.user)
    try:
        data = json.loads(request.body or b'{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'message': '无效的 JSON 数据'}, status=400)

    outcome = submit_game_result(
        student, dungeon, stage,
        score=data.get('score', 0),
        time_spent=data.get('time_spent', 0),
        correct_count=data.get('correct_count', 0),
        total_count=data.get('total_count', 0),
    )
    return JsonResponse(_outcome_payload(outcome, dungeon))


@login_required
def dungeon_state_view(request, dungeon_id):
    """轻量状态接口，前端在战败重试 / 道具使用后用来同步面板。"""
    dungeon = get_object_or_404(
        Dungeon.objects.prefetch_related('stages'), pk=dungeon_id, is_active=True,
    )
    student = get_or_create_student(request.user)
    progress, stage, _ = service_enter_dungeon(student, dungeon)
    stages = list(dungeon.stages.all())
    return JsonResponse({
        'hp': progress.hp,
        'max_hp': progress.max_hp,
        'skill_energy': progress.skill_energy,
        'shield': progress.shield,
        'combo_count': progress.combo_count,
        'current_stage_index': progress.current_stage_index,
        'score': progress.score,
        'turn_count': progress.turn_count,
        'is_completed': progress.is_completed,
        'total_stages': len(stages),
        'current_stage': _stage_payload(stage),
    })


@login_required
def use_item(request, dungeon_id):
    dungeon = get_object_or_404(Dungeon, pk=dungeon_id, is_active=True)
    student = get_or_create_student(request.user)
    if request.method == 'POST':
        form = DungeonItemUseForm(request.POST)
        if form.is_valid():
            item = get_object_or_404(DungeonItem, pk=form.cleaned_data['item_id'])
            qty = form.cleaned_data['quantity']
            ok, msg = use_dungeon_item(student, item, qty)
            if ok:
                progress = StudentDungeonProgress.objects.get(student=student, dungeon=dungeon)
                if item.item_type == 'heal':
                    progress.hp = min(progress.max_hp, progress.hp + item.value * qty)
                    progress.save(update_fields=['hp'])
                elif item.item_type == 'energy':
                    progress.skill_energy = min(100, progress.skill_energy + item.value * qty)
                    progress.save(update_fields=['skill_energy'])
                messages.success(request, msg)
            else:
                messages.warning(request, msg)
    return redirect('dungeon_detail', dungeon_id=dungeon.id)


@login_required
def open_chest(request, dungeon_id, chest_id):
    dungeon = get_object_or_404(Dungeon, pk=dungeon_id, is_active=True)
    chest = get_object_or_404(DungeonChest, pk=chest_id, dungeon=dungeon)
    student = get_or_create_student(request.user)
    ok, msg = open_dungeon_chest(student, chest)
    if ok:
        messages.success(request, msg)
    else:
        messages.info(request, msg)
    return redirect('dungeon_detail', dungeon_id=dungeon.id)


# ---------------------------------------------------------------------------
# 排行 / 个人中心
# ---------------------------------------------------------------------------

def leaderboard(request):
    students = (
        StudentProfile.objects
        .annotate(completed_count=Count('lesson_progress', filter=Q(lesson_progress__is_completed=True)))
        .order_by('-total_xp', '-level', '-completed_count')[:50]
    )
    return render(request, 'learning/leaderboard.html', {'students': students})


@login_required
def profile(request):
    """Unified profile page — account / security / student / teacher sections.

    Each section POSTs with a hidden ``section`` field so we only re-bind
    the form the user actually submitted. Other forms render in their
    pristine state.
    """
    from apps.classroom.forms import TeacherProfileForm
    from apps.classroom.models import TeacherProfile

    student = get_or_create_student(request.user)
    teacher = getattr(request.user, 'teacher_profile', None)

    student_form = ProfileForm(instance=student)
    teacher_form = TeacherProfileForm(instance=teacher) if teacher else None

    if request.method == 'POST':
        section = request.POST.get('section')
        if section == 'student':
            student_form = ProfileForm(request.POST, instance=student)
            if student_form.is_valid():
                student_form.save()
                messages.success(request, '个人资料已保存。')
                return redirect('profile')
        elif section == 'teacher' and teacher is not None:
            teacher_form = TeacherProfileForm(request.POST, instance=teacher)
            if teacher_form.is_valid():
                teacher_form.save()
                messages.success(request, '教师资料已保存。')
                return redirect('profile')
        else:
            messages.error(request, '未知的提交目标。')
            return redirect('profile')

    return render(request, 'learning/profile.html', {
        'student': student,
        'teacher': teacher,
        'student_form': student_form,
        'teacher_form': teacher_form,
    })
