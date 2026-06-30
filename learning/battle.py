"""副本战斗引擎。

把胜负判定与状态变化集中到一个模块——任何一种关卡入口（答题 / 小游戏 / 未来新增类型）
只需要计算出 `JudgeResult`，然后调用 `run_battle_turn`，剩下的连击、扣血、随机事件、
通关结算、技能冷却统一由本模块处理。
"""
from dataclasses import dataclass, field
from typing import Any, List, Optional
import random

from django.db.models import F
from django.utils import timezone

from .models import (
    Badge,
    DungeonItem,
    StudentBadge,
    StudentDungeonChest,
    StudentDungeonItem,
    StudentSkill,
)


RANDOM_EVENTS = (
    {'type': 'heal',     'message': '✨ 治疗泉水！回复 15 HP', 'value': 15, 'weight': 15},
    {'type': 'energy',   'message': '⚡ 能量水晶！回复 15 能量', 'value': 15, 'weight': 15},
    {'type': 'damage',   'message': '💀 陷阱！损失 10 HP',     'value': 10, 'weight': 10},
    {'type': 'nothing',  'message': '继续前进...',             'value': 0,  'weight': 50},
    {'type': 'treasure', 'message': '💰 隐藏宝箱！获得 30 XP', 'value': 30, 'weight': 10},
)


@dataclass
class JudgeResult:
    """胜负判定结果。由调用方根据具体玩法构造。"""
    passed: bool
    multiplier: int = 1
    extra_xp: int = 0
    success_label: str = '普通攻击'
    is_weakness: bool = False


@dataclass
class TurnOutcome:
    """一回合的完整结果，可直接序列化给前端。"""
    progress: Any
    success: bool = False
    advanced: bool = False
    dungeon_completed: bool = False
    defeated: bool = False
    message: str = ''
    badges: List[Any] = field(default_factory=list)
    damage_dealt: int = 0
    damage_taken: int = 0
    shield_absorbed: int = 0
    xp_gained: int = 0
    multiplier: int = 1
    is_weakness: bool = False
    skill_name: str = ''
    random_event: Optional[dict] = None
    fresh_logs: List[dict] = field(default_factory=list)


def _log(progress, stage, action_type, message, *, damage=0, heal=0, fresh_logs=None):
    progress.add_battle_log(stage, action_type, message, damage=damage, heal=heal)
    if fresh_logs is not None:
        fresh_logs.append({
            'action_type': action_type,
            'message': message,
            'damage': damage,
            'heal': heal,
        })


def apply_skill(student, progress, stage, skill_id, *, fresh_logs=None):
    """尝试应用技能。返回 (skill, damage_bonus, used)。"""
    if not skill_id:
        return None, 0, False
    student_skill = (
        StudentSkill.objects
        .select_for_update()
        .filter(student=student, skill_id=skill_id, unlocked=True)
        .first()
    )
    if not student_skill or student_skill.current_cooldown != 0:
        return None, 0, False
    skill = student_skill.skill
    if progress.skill_energy < skill.energy_cost:
        return None, 0, False

    progress.skill_energy -= skill.energy_cost
    student_skill.current_cooldown = skill.cooldown_turns
    student_skill.save(update_fields=['current_cooldown'])

    if skill.skill_type == 'heal':
        heal = skill.heal_amount
        progress.hp = min(progress.max_hp, progress.hp + heal)
        _log(progress, stage, 'heal', f'使用 {skill.name}，恢复 {heal} HP',
             heal=heal, fresh_logs=fresh_logs)
    elif skill.skill_type == 'defense':
        progress.shield += skill.shield_amount
        _log(progress, stage, 'skill', f'使用 {skill.name}，获得 {skill.shield_amount} 护盾',
             fresh_logs=fresh_logs)
    elif skill.skill_type == 'attack':
        _log(progress, stage, 'skill', f'蓄能：{skill.name}（伤害 +{skill.damage_bonus}）',
             fresh_logs=fresh_logs)
    else:
        _log(progress, stage, 'skill', f'激活技能：{skill.name}', fresh_logs=fresh_logs)

    return skill, skill.damage_bonus, True


def _absorb_with_shield(progress, raw_damage):
    if progress.shield <= 0 or raw_damage <= 0:
        return raw_damage, 0
    absorbed = min(progress.shield, raw_damage)
    progress.shield -= absorbed
    return raw_damage - absorbed, absorbed


def _roll_random_event(student, progress, stage, fresh_logs):
    weights = [e['weight'] for e in RANDOM_EVENTS]
    pick = random.choices(RANDOM_EVENTS, weights=weights)[0]
    event_type = pick['type']
    val = pick['value']
    if event_type == 'heal':
        progress.hp = min(progress.max_hp, progress.hp + val)
        _log(progress, stage, 'heal', pick['message'], heal=val, fresh_logs=fresh_logs)
    elif event_type == 'energy':
        progress.skill_energy = min(100, progress.skill_energy + val)
        _log(progress, stage, 'item', pick['message'], fresh_logs=fresh_logs)
    elif event_type == 'damage':
        progress.hp = max(0, progress.hp - val)
        _log(progress, stage, 'damage', pick['message'], damage=val, fresh_logs=fresh_logs)
    elif event_type == 'treasure':
        student.gain_xp(val)
        _log(progress, stage, 'item', pick['message'], fresh_logs=fresh_logs)
    return pick


def tick_cooldowns(student):
    StudentSkill.objects.filter(student=student, current_cooldown__gt=0).update(
        current_cooldown=F('current_cooldown') - 1,
    )


def award_available_badges(student):
    completed = student.lesson_progress.filter(is_completed=True).count()
    owned_ids = set(
        StudentBadge.objects.filter(student=student).values_list('badge_id', flat=True)
    )
    eligible = Badge.objects.filter(
        required_xp__lte=student.total_xp,
        required_lessons__lte=completed,
    ).exclude(id__in=owned_ids)
    return [StudentBadge.objects.create(student=student, badge=b) for b in eligible]


def open_chest(student, chest):
    if StudentDungeonChest.objects.filter(student=student, chest=chest).exists():
        return False, '宝箱已经领取过了'
    StudentDungeonChest.objects.create(student=student, chest=chest)
    student.gain_xp(chest.xp_reward)
    if chest.item_reward_name and chest.item_reward_quantity > 0:
        item, _ = DungeonItem.objects.get_or_create(
            name=chest.item_reward_name,
            defaults={'description': f'{chest.name}掉落道具', 'value': 20},
        )
        owned, _ = StudentDungeonItem.objects.get_or_create(student=student, item=item)
        owned.quantity += chest.item_reward_quantity
        owned.save(update_fields=['quantity'])
    return True, f'获得 {chest.xp_reward} XP'


def finalize_dungeon_reward(student, dungeon):
    """通关时按 drop_rate 滚动开启未领取的宝箱。"""
    claimed = []
    for chest in dungeon.chests.all():
        rate = max(1, min(100, chest.drop_rate or 0))
        if random.randint(1, 100) > rate:
            continue
        if StudentDungeonChest.objects.filter(student=student, chest=chest).exists():
            continue
        ok, _ = open_chest(student, chest)
        if ok:
            claimed.append(chest)
    return claimed


def run_battle_turn(student, dungeon, stage, progress, judge,
                    *, skill=None, skill_bonus=0, skill_used=False):
    """执行一回合战斗。返回 TurnOutcome。"""
    fresh_logs: list = []
    outcome = TurnOutcome(progress=progress, fresh_logs=fresh_logs)
    outcome.skill_name = skill.name if skill else ''

    progress.turn_count += 1

    # ---------- 失败分支 ----------
    if not judge.passed:
        raw = stage.monster_attack
        final, absorbed = _absorb_with_shield(progress, raw)
        if absorbed > 0:
            _log(progress, stage, 'damage', f'护盾吸收 {absorbed} 伤害', fresh_logs=fresh_logs)
        progress.hp = max(progress.hp - final, 0)
        progress.score = max(progress.score - 10, 0)
        progress.combo_count = 0

        msg = f'被 {stage.monster_name or "怪物"} 攻击，损失 {final} HP'
        _log(progress, stage, 'damage', msg, damage=final, fresh_logs=fresh_logs)

        outcome.damage_taken = final
        outcome.shield_absorbed = absorbed

        tick_cooldowns(student)
        if progress.hp <= 0:
            _log(progress, stage, 'defeat', '战斗失败！', fresh_logs=fresh_logs)
            outcome.message = f'被 {stage.monster_name or "怪物"} 击败！'
            outcome.defeated = True
        else:
            outcome.message = msg

        progress.save(update_fields=[
            'hp', 'score', 'skill_energy', 'shield', 'combo_count', 'turn_count',
        ])
        return outcome

    # ---------- 成功分支 ----------
    progress.combo_count += 1
    combo_bonus = min(progress.combo_count * 5, 30)
    base_xp = stage.xp_reward + max(skill_bonus, 0) + combo_bonus + max(judge.extra_xp, 0)
    total_xp = base_xp * max(1, judge.multiplier)

    student.gain_xp(total_xp)

    progress.score += total_xp
    heal_amount = 10 + (progress.combo_count // 3) * 5
    progress.hp = min(progress.max_hp, progress.hp + heal_amount)

    if judge.is_weakness:
        _log(progress, stage, 'weakness',
             f'🔥 弱点攻击！伤害 x{judge.multiplier}', fresh_logs=fresh_logs)

    action_type = 'skill' if skill_used else 'attack'
    label = '弱点攻击' if judge.is_weakness else judge.success_label
    _log(progress, stage, action_type,
         f'{label}击败 {stage.monster_name or "怪物"}！获得 {total_xp} XP',
         damage=total_xp, fresh_logs=fresh_logs)

    outcome.damage_dealt = total_xp
    outcome.xp_gained = total_xp
    outcome.multiplier = max(1, judge.multiplier)
    outcome.is_weakness = judge.is_weakness

    stages = list(dungeon.stages.all())
    is_last_stage = progress.current_stage_index + 1 >= len(stages)

    if is_last_stage:
        progress.is_completed = True
        progress.completed_at = timezone.now()
        progress.score += dungeon.xp_reward
        progress.hp = progress.max_hp
        _log(progress, stage, 'victory',
             f'🎉 通关成功！获得副本奖励 {dungeon.xp_reward} XP', fresh_logs=fresh_logs)
        progress.save()
        claimed = finalize_dungeon_reward(student, dungeon)
        outcome.success = True
        outcome.advanced = True
        outcome.dungeon_completed = True
        outcome.message = f'通关成功，已开启 {len(claimed)} 个宝箱'
        outcome.badges = award_available_badges(student)
        return outcome

    outcome.random_event = _roll_random_event(student, progress, stage, fresh_logs)
    progress.current_stage_index += 1
    tick_cooldowns(student)
    progress.save(update_fields=[
        'score', 'hp', 'current_stage_index', 'skill_energy',
        'shield', 'combo_count', 'turn_count',
    ])

    outcome.success = True
    outcome.advanced = True
    outcome.message = f'击败了 {stage.monster_name or "怪物"}'
    return outcome
