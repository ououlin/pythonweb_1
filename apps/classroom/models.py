"""Classroom domain models.

Boundaries:
- ``TeacherProfile`` is the inverse of ``learning.StudentProfile`` — a User
  can be either (or both). Role checks go through ``apps.classroom.roles``.
- ``Classroom`` is owned by a single teacher; multi-teacher / multi-school
  comes later (see ROADMAP Q3 multi-tenant).
- ``Assignment`` references ``learning.Lesson`` via FK — that's a permitted
  cross-domain reference because ``learning`` is the canonical content
  domain. The reverse direction (learning depending on classroom) is
  forbidden; classroom listens to learning via signals.
"""
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


def _generate_invite_code() -> str:
    # 8 chars, ambiguity-safe alphabet
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(8))


class TeacherProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='teacher_profile', verbose_name='用户',
    )
    display_name = models.CharField(max_length=80, verbose_name='教师姓名')
    school = models.CharField(max_length=120, blank=True, verbose_name='所属学校')
    department = models.CharField(max_length=120, blank=True, verbose_name='院系')
    bio = models.TextField(blank=True, verbose_name='教师简介')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = '教师档案'
        verbose_name_plural = '教师档案'

    def __str__(self) -> str:
        return self.display_name or self.user.username


class Classroom(models.Model):
    teacher = models.ForeignKey(
        TeacherProfile, on_delete=models.CASCADE,
        related_name='classrooms', verbose_name='任课教师',
    )
    name = models.CharField(max_length=120, verbose_name='班级名称')
    description = models.TextField(blank=True, verbose_name='班级简介')
    invite_code = models.CharField(
        max_length=16, unique=True, default=_generate_invite_code,
        verbose_name='邀请码',
    )
    is_archived = models.BooleanField(default=False, verbose_name='是否归档')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '班级'
        verbose_name_plural = '班级'
        indexes = [
            models.Index(fields=['teacher', 'is_archived']),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def student_count(self) -> int:
        return self.enrollments.filter(is_active=True).count()

    def regenerate_invite_code(self) -> str:
        self.invite_code = _generate_invite_code()
        self.save(update_fields=['invite_code'])
        return self.invite_code


class ClassEnrollment(models.Model):
    classroom = models.ForeignKey(
        Classroom, on_delete=models.CASCADE,
        related_name='enrollments', verbose_name='班级',
    )
    student = models.ForeignKey(
        'learning.StudentProfile', on_delete=models.CASCADE,
        related_name='classroom_enrollments', verbose_name='学生',
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True, verbose_name='是否在册')

    class Meta:
        unique_together = ('classroom', 'student')
        verbose_name = '班级成员'
        verbose_name_plural = '班级成员'
        indexes = [
            models.Index(fields=['student', 'is_active']),
        ]

    def __str__(self) -> str:
        return f'{self.classroom} - {self.student}'


class Assignment(models.Model):
    classroom = models.ForeignKey(
        Classroom, on_delete=models.CASCADE,
        related_name='assignments', verbose_name='所属班级',
    )
    title = models.CharField(max_length=200, verbose_name='作业标题')
    description = models.TextField(blank=True, verbose_name='作业说明')
    due_at = models.DateTimeField(null=True, blank=True, verbose_name='截止时间')
    is_published = models.BooleanField(default=True, verbose_name='是否发布')
    created_by = models.ForeignKey(
        TeacherProfile, on_delete=models.SET_NULL, null=True,
        related_name='created_assignments', verbose_name='创建者',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = '作业'
        verbose_name_plural = '作业'
        indexes = [
            models.Index(fields=['classroom', 'is_published']),
            models.Index(fields=['due_at']),
        ]

    def __str__(self) -> str:
        return f'{self.classroom.name} - {self.title}'

    @property
    def is_overdue(self) -> bool:
        return bool(self.due_at and self.due_at < timezone.now())

    @property
    def lesson_count(self) -> int:
        return self.lessons.count()


class AssignmentLesson(models.Model):
    """A single lesson required by an assignment.

    Kept as a separate model (rather than M2M with through table) so we
    can attach per-lesson metadata later (weight, deadline override).
    """
    assignment = models.ForeignKey(
        Assignment, on_delete=models.CASCADE,
        related_name='lessons', verbose_name='所属作业',
    )
    lesson = models.ForeignKey(
        'learning.Lesson', on_delete=models.CASCADE,
        related_name='assignment_links', verbose_name='关卡',
    )
    order = models.PositiveIntegerField(default=1, verbose_name='排序')

    class Meta:
        ordering = ['order']
        unique_together = ('assignment', 'lesson')
        verbose_name = '作业关卡'
        verbose_name_plural = '作业关卡'


class AssignmentSubmission(models.Model):
    """Per-student × per-lesson progress under one assignment.

    Created lazily — first time a student opens an assignment, we
    materialise one row per lesson. Auto-graded by the signal handler when
    ``learning.StudentLessonProgress`` flips to completed.
    """
    STATUS_PENDING = 'pending'
    STATUS_COMPLETED = 'completed'
    STATUS_LATE = 'late'
    STATUS_CHOICES = [
        (STATUS_PENDING, '未完成'),
        (STATUS_COMPLETED, '已完成'),
        (STATUS_LATE, '已逾期完成'),
    ]

    assignment = models.ForeignKey(
        Assignment, on_delete=models.CASCADE,
        related_name='submissions', verbose_name='作业',
    )
    student = models.ForeignKey(
        'learning.StudentProfile', on_delete=models.CASCADE,
        related_name='assignment_submissions', verbose_name='学生',
    )
    lesson = models.ForeignKey(
        'learning.Lesson', on_delete=models.CASCADE,
        related_name='assignment_submissions', verbose_name='关卡',
    )
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES,
        default=STATUS_PENDING, verbose_name='状态',
    )
    score = models.PositiveIntegerField(default=0, verbose_name='得分')
    teacher_comment = models.TextField(blank=True, verbose_name='教师评语')
    submitted_at = models.DateTimeField(null=True, blank=True, verbose_name='提交时间')
    graded_by = models.ForeignKey(
        TeacherProfile, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='graded_submissions', verbose_name='批改教师',
    )
    graded_at = models.DateTimeField(null=True, blank=True, verbose_name='批改时间')

    class Meta:
        unique_together = ('assignment', 'student', 'lesson')
        verbose_name = '作业提交'
        verbose_name_plural = '作业提交'
        indexes = [
            models.Index(fields=['assignment', 'status']),
            models.Index(fields=['student', 'status']),
        ]

    def __str__(self) -> str:
        return f'{self.student} - {self.assignment.title} - {self.lesson.title}'
