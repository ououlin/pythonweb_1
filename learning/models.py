import json

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, verbose_name='用户')
    nickname = models.CharField(max_length=50, verbose_name='昵称')
    school = models.CharField(max_length=100, blank=True, verbose_name='学校')
    major = models.CharField(max_length=100, blank=True, verbose_name='专业')
    level = models.PositiveIntegerField(default=1, verbose_name='等级')
    total_xp = models.PositiveIntegerField(default=0, verbose_name='总经验')
    streak_days = models.PositiveIntegerField(default=0, verbose_name='连续学习天数')
    bio = models.TextField(blank=True, verbose_name='个人简介')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '学生档案'
        verbose_name_plural = '学生档案'
        indexes = [
            # 排行榜 / 首页 top_students 都按 (-total_xp, -level) 取前 N。
            models.Index(fields=['-total_xp', '-level'], name='idx_student_rank'),
        ]

    def __str__(self):
        return self.nickname or self.user.username

    @property
    def next_level_xp(self):
        return self.level * 200

    def update_level(self):
        self.level = max(1, self.total_xp // 200 + 1)

    def gain_xp(self, amount):
        """增减 XP 并自动持久化等级。amount 可为负。"""
        if amount == 0:
            return
        self.total_xp = max(0, self.total_xp + amount)
        self.update_level()
        self.save(update_fields=['total_xp', 'level'])


class CoursePath(models.Model):
    title = models.CharField(max_length=200, verbose_name='路径名称')
    description = models.TextField(verbose_name='路径说明')
    difficulty = models.CharField(
        max_length=20,
        choices=[('beginner', '零基础'), ('primary', '入门'), ('intermediate', '进阶')],
        default='beginner',
        verbose_name='难度',
    )
    order = models.PositiveIntegerField(default=1, verbose_name='排序')
    color_theme = models.CharField(max_length=30, default='#6C63FF', verbose_name='主题色')
    icon = models.CharField(max_length=50, default='AI', verbose_name='图标文本')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')

    class Meta:
        ordering = ['order']
        verbose_name = '学习路径'
        verbose_name_plural = '学习路径'

    def __str__(self):
        return self.title

    @property
    def total_xp(self):
        return sum(module.total_xp for module in self.modules.all())


class Module(models.Model):
    course_path = models.ForeignKey(CoursePath, related_name='modules', on_delete=models.CASCADE, verbose_name='所属路径')
    title = models.CharField(max_length=200, verbose_name='模块名称')
    description = models.TextField(verbose_name='模块说明')
    order = models.PositiveIntegerField(default=1, verbose_name='排序')

    class Meta:
        ordering = ['order']
        verbose_name = '学习模块'
        verbose_name_plural = '学习模块'

    def __str__(self):
        return f'{self.course_path.title} - {self.title}'

    @property
    def total_xp(self):
        return sum(lesson.xp_reward for lesson in self.lessons.all())


class Lesson(models.Model):
    module = models.ForeignKey(Module, related_name='lessons', on_delete=models.CASCADE, verbose_name='所属模块')
    title = models.CharField(max_length=200, verbose_name='关卡标题')
    summary = models.TextField(verbose_name='关卡简介')
    content = models.TextField(verbose_name='学习内容')
    xp_reward = models.PositiveIntegerField(default=50, verbose_name='奖励经验')
    order = models.PositiveIntegerField(default=1, verbose_name='排序')
    estimated_minutes = models.PositiveIntegerField(default=30, verbose_name='建议时长')
    challenge_question = models.CharField(max_length=255, blank=True, verbose_name='挑战问题')
    challenge_answer = models.CharField(max_length=255, blank=True, verbose_name='标准答案')

    class Meta:
        ordering = ['order']
        verbose_name = '学习关卡'
        verbose_name_plural = '学习关卡'

    def __str__(self):
        return self.title


class Badge(models.Model):
    name = models.CharField(max_length=100, verbose_name='徽章名称')
    description = models.TextField(verbose_name='徽章描述')
    icon = models.CharField(max_length=30, default='★', verbose_name='徽章图标')
    required_xp = models.PositiveIntegerField(default=0, verbose_name='所需经验')
    required_lessons = models.PositiveIntegerField(default=0, verbose_name='所需完成关卡数')

    class Meta:
        verbose_name = '徽章'
        verbose_name_plural = '徽章'

    def __str__(self):
        return self.name


class StudentLessonProgress(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='lesson_progress', on_delete=models.CASCADE)
    lesson = models.ForeignKey(Lesson, related_name='student_progress', on_delete=models.CASCADE)
    is_completed = models.BooleanField(default=False, verbose_name='是否完成')
    score = models.PositiveIntegerField(default=0, verbose_name='挑战得分')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='完成时间')

    class Meta:
        unique_together = ('student', 'lesson')
        verbose_name = '学习进度'
        verbose_name_plural = '学习进度'
        indexes = [
            # analytics 的雷达 / 概览 / 时间线：按学生取已完成进度并按完成时间开窗。
            models.Index(fields=['student', 'is_completed', 'completed_at'],
                         name='idx_slp_student_done'),
            # hard_lessons / 单关聚合：按关卡分组统计已完成进度。
            models.Index(fields=['lesson', 'is_completed'], name='idx_slp_lesson_done'),
        ]

    def __str__(self):
        return f'{self.student} - {self.lesson}'

    def mark_completed(self, score=100):
        if not self.is_completed:
            self.is_completed = True
            self.score = score
            self.completed_at = timezone.now()
            self.student.total_xp += self.lesson.xp_reward
            self.student.update_level()
            self.student.save()
            self.save()


class StudentBadge(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='badges', on_delete=models.CASCADE)
    badge = models.ForeignKey(Badge, related_name='owners', on_delete=models.CASCADE)
    awarded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'badge')
        verbose_name = '学生徽章'
        verbose_name_plural = '学生徽章'

    def __str__(self):
        return f'{self.student} - {self.badge}'


class Dungeon(models.Model):
    title = models.CharField(max_length=120, verbose_name='副本名称')
    subtitle = models.CharField(max_length=200, blank=True, verbose_name='副本副标题')
    description = models.TextField(verbose_name='副本说明')
    difficulty = models.CharField(
        max_length=20,
        choices=[('easy', '简单'), ('normal', '普通'), ('hard', '困难')],
        default='easy',
        verbose_name='副本难度',
    )
    recommended_level = models.PositiveIntegerField(default=1, verbose_name='推荐等级')
    xp_reward = models.PositiveIntegerField(default=80, verbose_name='通关经验')
    badge_reward_text = models.CharField(max_length=100, blank=True, verbose_name='奖励提示')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    order = models.PositiveIntegerField(default=1, verbose_name='排序')

    class Meta:
        ordering = ['order']
        verbose_name = '游戏副本'
        verbose_name_plural = '游戏副本'

    def __str__(self):
        return self.title


class MonsterType(models.Model):
    name = models.CharField(max_length=80, verbose_name='怪物类型名称')
    icon = models.CharField(max_length=30, default='👾', verbose_name='怪物图标')
    color = models.CharField(max_length=7, default='#ef4444', verbose_name='怪物颜色')
    description = models.CharField(max_length=200, blank=True, verbose_name='类型描述')
    weakness_element = models.CharField(
        max_length=20,
        choices=[('fire', '火'), ('water', '水'), ('wind', '风'), ('earth', '地'), ('light', '光'), ('dark', '暗')],
        blank=True,
        verbose_name='弱点元素',
    )

    class Meta:
        verbose_name = '怪物类型'
        verbose_name_plural = '怪物类型'

    def __str__(self):
        return self.name


class Skill(models.Model):
    name = models.CharField(max_length=80, verbose_name='技能名称')
    description = models.CharField(max_length=200, verbose_name='技能描述')
    icon = models.CharField(max_length=30, default='⚔️', verbose_name='技能图标')
    energy_cost = models.PositiveIntegerField(default=20, verbose_name='能量消耗')
    damage_bonus = models.PositiveIntegerField(default=20, verbose_name='伤害加成')
    heal_amount = models.PositiveIntegerField(default=0, verbose_name='治疗量')
    shield_amount = models.PositiveIntegerField(default=0, verbose_name='护盾量')
    skill_type = models.CharField(
        max_length=20,
        choices=[('attack', '攻击'), ('heal', '治疗'), ('defense', '防御'), ('special', '特殊')],
        default='attack',
        verbose_name='技能类型',
    )
    cooldown_turns = models.PositiveIntegerField(default=0, verbose_name='冷却回合')

    class Meta:
        verbose_name = '技能'
        verbose_name_plural = '技能'

    def __str__(self):
        return self.name


class DungeonStage(models.Model):
    GAME_TYPES = [
        ('quiz', '答题'),
        ('typing_race', '打字竞速'),
        ('memory_match', '记忆翻牌'),
        ('code_sort', '代码排序'),
        ('math_speed', '数学速算'),
        ('click_reaction', '反应点击'),
        ('dodge_game', '躲避障碍'),
    ]
    dungeon = models.ForeignKey(Dungeon, related_name='stages', on_delete=models.CASCADE, verbose_name='所属副本')
    title = models.CharField(max_length=120, verbose_name='关卡名称')
    description = models.TextField(verbose_name='关卡说明')
    task_type = models.CharField(
        max_length=20,
        choices=GAME_TYPES,
        default='quiz',
        verbose_name='任务类型',
    )
    order = models.PositiveIntegerField(default=1, verbose_name='排序')
    xp_reward = models.PositiveIntegerField(default=20, verbose_name='阶段经验')
    target_answer = models.CharField(max_length=255, blank=True, verbose_name='目标答案')
    hint = models.CharField(max_length=255, blank=True, verbose_name='提示')
    monster_name = models.CharField(max_length=80, blank=True, verbose_name='怪物名称')
    monster_type = models.ForeignKey(MonsterType, on_delete=models.SET_NULL, null=True, blank=True, related_name='stages', verbose_name='怪物类型')
    monster_hp = models.PositiveIntegerField(default=100, verbose_name='怪物血量')
    monster_attack = models.PositiveIntegerField(default=10, verbose_name='怪物攻击力')
    weakness_answer = models.CharField(max_length=255, blank=True, verbose_name='怪物弱点答案')
    weakness_multiplier = models.PositiveIntegerField(default=2, verbose_name='弱点倍率')
    is_boss = models.BooleanField(default=False, verbose_name='是否 Boss')
    special_ability = models.CharField(max_length=255, blank=True, verbose_name='特殊技能描述')
    game_config = models.TextField(default='{}', blank=True, verbose_name='游戏配置')

    class Meta:
        ordering = ['order']
        verbose_name = '副本关卡'
        verbose_name_plural = '副本关卡'

    def __str__(self):
        return f'{self.dungeon.title} - {self.title}'

    @property
    def monster_icon(self):
        if self.monster_type:
            return self.monster_type.icon
        return '👾'

    @property
    def monster_color(self):
        if self.monster_type:
            return self.monster_type.color
        return '#ef4444'

    @property
    def game_type_label(self):
        labels = dict(self.GAME_TYPES)
        return labels.get(self.task_type, '答题')

    @property
    def game_config_dict(self):
        try:
            return json.loads(self.game_config)
        except (json.JSONDecodeError, TypeError):
            return {}


class BattleLog(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='battle_logs', on_delete=models.CASCADE)
    dungeon = models.ForeignKey(Dungeon, related_name='battle_logs', on_delete=models.CASCADE)
    stage = models.ForeignKey(DungeonStage, related_name='battle_logs', on_delete=models.SET_NULL, null=True)
    turn_number = models.PositiveIntegerField(default=1, verbose_name='回合数')
    action_type = models.CharField(
        max_length=20,
        choices=[('attack', '攻击'), ('skill', '技能'), ('item', '道具'), ('damage', '受伤'), ('heal', '治疗'), ('weakness', '弱点攻击'), ('victory', '胜利'), ('defeat', '失败')],
        verbose_name='动作类型',
    )
    message = models.CharField(max_length=500, verbose_name='日志消息')
    damage = models.IntegerField(default=0, verbose_name='伤害值')
    heal = models.IntegerField(default=0, verbose_name='治疗值')
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['timestamp']
        verbose_name = '战斗日志'
        verbose_name_plural = '战斗日志'
        indexes = [
            # 副本详情页：filter(student, dungeon).order_by('-timestamp')[:20]
            models.Index(fields=['student', 'dungeon', '-timestamp'],
                         name='idx_battlelog_recent'),
        ]

    def __str__(self):
        return f'{self.student} - {self.action_type}: {self.message}'


class StudentSkill(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='skills', on_delete=models.CASCADE)
    skill = models.ForeignKey(Skill, related_name='students', on_delete=models.CASCADE)
    current_cooldown = models.PositiveIntegerField(default=0, verbose_name='当前冷却')
    unlocked = models.BooleanField(default=True, verbose_name='是否解锁')

    class Meta:
        unique_together = ('student', 'skill')
        verbose_name = '学生技能'
        verbose_name_plural = '学生技能'

    def __str__(self):
        return f'{self.student} - {self.skill.name}'


class StudentDungeonProgress(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='dungeon_progress', on_delete=models.CASCADE)
    dungeon = models.ForeignKey(Dungeon, related_name='student_progress', on_delete=models.CASCADE)
    current_stage_index = models.PositiveIntegerField(default=0, verbose_name='当前阶段')
    is_completed = models.BooleanField(default=False, verbose_name='是否通关')
    score = models.PositiveIntegerField(default=0, verbose_name='副本得分')
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name='通关时间')
    hp = models.PositiveIntegerField(default=100, verbose_name='当前血量')
    max_hp = models.PositiveIntegerField(default=100, verbose_name='最大血量')
    skill_energy = models.PositiveIntegerField(default=100, verbose_name='技能能量')
    shield = models.PositiveIntegerField(default=0, verbose_name='护盾值')
    turn_count = models.PositiveIntegerField(default=0, verbose_name='回合数')
    combo_count = models.PositiveIntegerField(default=0, verbose_name='连击数')

    class Meta:
        unique_together = ('student', 'dungeon')
        verbose_name = '学生副本进度'
        verbose_name_plural = '学生副本进度'

    def __str__(self):
        return f'{self.student} - {self.dungeon}'

    def add_battle_log(self, stage, action_type, message, damage=0, heal=0):
        BattleLog.objects.create(
            student=self.student,
            dungeon=self.dungeon,
            stage=stage,
            turn_number=self.turn_count,
            action_type=action_type,
            message=message,
            damage=damage,
            heal=heal,
        )


class DungeonItem(models.Model):
    name = models.CharField(max_length=80, verbose_name='道具名称')
    description = models.CharField(max_length=200, verbose_name='道具说明')
    item_type = models.CharField(
        max_length=20,
        choices=[('heal', '回血'), ('energy', '回能'), ('boost', '强化')],
        default='heal',
        verbose_name='道具类型',
    )
    value = models.PositiveIntegerField(default=20, verbose_name='数值')
    is_active = models.BooleanField(default=True, verbose_name='是否启用')
    order = models.PositiveIntegerField(default=1, verbose_name='排序')

    class Meta:
        ordering = ['order']
        verbose_name = '副本道具'
        verbose_name_plural = '副本道具'

    def __str__(self):
        return self.name


class StudentDungeonItem(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='dungeon_items', on_delete=models.CASCADE)
    item = models.ForeignKey(DungeonItem, related_name='owners', on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=0, verbose_name='数量')

    class Meta:
        unique_together = ('student', 'item')
        verbose_name = '学生副本道具'
        verbose_name_plural = '学生副本道具'

    def __str__(self):
        return f'{self.student} - {self.item} x{self.quantity}'


class DungeonChest(models.Model):
    dungeon = models.ForeignKey(Dungeon, related_name='chests', on_delete=models.CASCADE, verbose_name='所属副本')
    name = models.CharField(max_length=80, verbose_name='宝箱名称')
    description = models.CharField(max_length=200, verbose_name='宝箱说明')
    xp_reward = models.PositiveIntegerField(default=50, verbose_name='经验奖励')
    item_reward_name = models.CharField(max_length=80, blank=True, verbose_name='道具奖励名称')
    item_reward_quantity = models.PositiveIntegerField(default=0, verbose_name='道具奖励数量')
    drop_rate = models.PositiveIntegerField(default=100, verbose_name='掉落率百分比')
    order = models.PositiveIntegerField(default=1, verbose_name='排序')

    class Meta:
        ordering = ['order']
        verbose_name = '副本宝箱'
        verbose_name_plural = '副本宝箱'

    def __str__(self):
        return f'{self.dungeon.title} - {self.name}'


class StudentDungeonChest(models.Model):
    student = models.ForeignKey(StudentProfile, related_name='dungeon_chests', on_delete=models.CASCADE)
    chest = models.ForeignKey(DungeonChest, related_name='claimed_by', on_delete=models.CASCADE)
    claimed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'chest')
        verbose_name = '学生副本宝箱'
        verbose_name_plural = '学生副本宝箱'

    def __str__(self):
        return f'{self.student} - {self.chest}'
