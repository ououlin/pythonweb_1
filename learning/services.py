"""业务编排层。

具体战斗逻辑住在 `learning.battle`，这里只负责：
- 学生 / 副本 / 关卡的入口校验
- 把 quiz / 小游戏两类入口映射成 `JudgeResult`，再交给战斗引擎
- 课程进度（与战斗无关）
"""
from django.db import transaction
from django.db.models import Count, Prefetch

from .battle import (
    JudgeResult,
    TurnOutcome,
    apply_skill,
    award_available_badges as _award_badges,
    finalize_dungeon_reward,
    open_chest,
    run_battle_turn,
    tick_cooldowns,
)
from .signals import lesson_completed
from .models import (
    CoursePath,
    DungeonItem,
    Lesson,
    Module,
    Skill,
    StudentDungeonItem,
    StudentDungeonProgress,
    StudentLessonProgress,
    StudentProfile,
    StudentSkill,
)


# ---------------------------------------------------------------------------
# 学生 / 课程相关
# ---------------------------------------------------------------------------

def get_or_create_student(user):
    profile, _ = StudentProfile.objects.get_or_create(
        user=user, defaults={'nickname': user.username},
    )
    return profile


def init_student_skills(student):
    for skill in Skill.objects.all():
        StudentSkill.objects.get_or_create(student=student, skill=skill)


def award_available_badges(student):
    """对外暴露的徽章发放（保留旧名字，兼容引用）。"""
    return _award_badges(student)


@transaction.atomic
def complete_lesson_for_student(student, lesson, answer=''):
    progress, _ = StudentLessonProgress.objects.select_for_update().get_or_create(
        student=student, lesson=lesson,
    )
    if progress.is_completed:
        return progress, [], False
    correct_answer = (lesson.challenge_answer or '').strip()
    normalized = (answer or '').strip()
    score = 100 if not correct_answer or normalized == correct_answer else 60
    progress.mark_completed(score=score)
    lesson_completed.send(
        sender=Lesson, student=student, lesson=lesson, score=score, is_new=True,
    )
    return progress, _award_badges(student), True


def get_dashboard_context(student):
    completed_count = student.lesson_progress.filter(is_completed=True).count()
    total_lessons = Lesson.objects.count()
    percent = int(completed_count / total_lessons * 100) if total_lessons else 0
    remaining_xp = max(student.next_level_xp - student.total_xp, 0)
    recent_lessons = Lesson.objects.select_related('module', 'module__course_path')[:6]
    return {
        'completed_count': completed_count,
        'total_lessons': total_lessons,
        'percent': percent,
        'remaining_xp': remaining_xp,
        'recent_lessons': recent_lessons,
    }


def get_path_queryset():
    return (
        CoursePath.objects.filter(is_active=True)
        .annotate(module_count=Count('modules'))
        .prefetch_related(
            Prefetch('modules', queryset=Module.objects.prefetch_related('lessons'))
        )
    )


# ---------------------------------------------------------------------------
# 副本 / 战斗相关
# ---------------------------------------------------------------------------

@transaction.atomic
def enter_dungeon(student, dungeon):
    progress, created = StudentDungeonProgress.objects.get_or_create(
        student=student, dungeon=dungeon,
    )
    if created:
        progress.hp = progress.max_hp
        progress.skill_energy = 100
        progress.shield = 0
        progress.turn_count = 0
        progress.combo_count = 0
        progress.save()
        init_student_skills(student)
    stages = list(dungeon.stages.all())
    if not stages:
        return progress, None, False
    stage = stages[min(progress.current_stage_index, len(stages) - 1)]
    return progress, stage, True


def _validate_stage(student, dungeon, stage):
    """锁定 progress 并校验当前阶段。返回 (progress, error_message)。"""
    progress, _ = StudentDungeonProgress.objects.select_for_update().get_or_create(
        student=student, dungeon=dungeon,
    )
    stages = list(dungeon.stages.all())
    if progress.is_completed or not stages:
        return progress, '副本已结束'
    current = stages[min(progress.current_stage_index, len(stages) - 1)]
    if current.id != stage.id:
        return progress, '当前不能挑战该层'
    return progress, None


def _error_outcome(progress, message):
    """validate 失败时返回的占位 outcome，方便 view 统一处理。"""
    return TurnOutcome(progress=progress, success=False, message=message)


@transaction.atomic
def complete_dungeon_stage(student, dungeon, stage, answer='', skill_id=None):
    """传统答题入口（保留兼容 form 表单提交）。"""
    progress, error = _validate_stage(student, dungeon, stage)
    if error:
        outcome = _error_outcome(progress, error)
        return outcome.progress, outcome.success, outcome.badges, outcome.message

    skill, bonus, used = apply_skill(student, progress, stage, skill_id)

    user_answer = (answer or '').strip()
    target = (stage.target_answer or '').strip()
    correct = user_answer == target if target else bool(user_answer)
    is_weakness = bool(stage.weakness_answer) and user_answer == stage.weakness_answer
    judge = JudgeResult(
        passed=correct,
        multiplier=stage.weakness_multiplier if is_weakness else 1,
        success_label='技能攻击' if used else '普通攻击',
        is_weakness=is_weakness,
    )

    outcome = run_battle_turn(
        student, dungeon, stage, progress, judge,
        skill=skill, skill_bonus=bonus, skill_used=used,
    )
    return outcome.progress, outcome.success, outcome.badges, outcome.message


@transaction.atomic
def submit_game_result(student, dungeon, stage, score, time_spent, correct_count, total_count):
    """前端动态小游戏入口。返回完整 TurnOutcome 给 view 使用。"""
    progress, error = _validate_stage(student, dungeon, stage)
    if error:
        return _error_outcome(progress, error)

    accuracy = correct_count / max(total_count, 1)
    passed = accuracy >= 0.6

    if passed:
        time_bonus = max(0, int((30 - min(time_spent, 30)) * 2))
        accuracy_bonus = int(accuracy * 20)
        extra = time_bonus + accuracy_bonus
        label = (
            f'极速击败' if time_bonus >= 30 else
            f'精准击败' if accuracy >= 0.95 else '击败'
        )
    else:
        extra = 0
        label = '击败'

    judge = JudgeResult(
        passed=passed,
        multiplier=1,
        extra_xp=extra,
        success_label=label,
    )

    return run_battle_turn(student, dungeon, stage, progress, judge)


# ---------------------------------------------------------------------------
# 道具 / 宝箱
# ---------------------------------------------------------------------------

def grant_demo_items(student):
    for item in DungeonItem.objects.filter(is_active=True)[:3]:
        owned, _ = StudentDungeonItem.objects.get_or_create(student=student, item=item)
        owned.quantity = max(owned.quantity, 2)
        owned.save(update_fields=['quantity'])
    init_student_skills(student)
    return True


@transaction.atomic
def use_dungeon_item(student, item, quantity=1):
    owned = (
        StudentDungeonItem.objects.select_for_update()
        .filter(student=student, item=item)
        .first()
    )
    if not owned or owned.quantity < quantity:
        return False, '道具数量不足'
    owned.quantity -= quantity
    owned.save(update_fields=['quantity'])
    return True, f'使用 {quantity} 个 {item.name}'


@transaction.atomic
def open_dungeon_chest(student, chest):
    return open_chest(student, chest)
