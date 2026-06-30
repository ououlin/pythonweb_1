from django.contrib import admin

from .models import (
    Assignment,
    AssignmentLesson,
    AssignmentSubmission,
    ClassEnrollment,
    Classroom,
    TeacherProfile,
)


@admin.register(TeacherProfile)
class TeacherProfileAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'user', 'school', 'department', 'created_at')
    search_fields = ('display_name', 'user__username', 'school')


class ClassEnrollmentInline(admin.TabularInline):
    model = ClassEnrollment
    extra = 0
    raw_id_fields = ('student',)


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ('name', 'teacher', 'invite_code', 'student_count', 'is_archived', 'created_at')
    list_filter = ('is_archived',)
    search_fields = ('name', 'teacher__display_name', 'invite_code')
    inlines = [ClassEnrollmentInline]


class AssignmentLessonInline(admin.TabularInline):
    model = AssignmentLesson
    extra = 0
    raw_id_fields = ('lesson',)


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ('title', 'classroom', 'due_at', 'is_published', 'created_at')
    list_filter = ('is_published', 'classroom')
    search_fields = ('title', 'classroom__name')
    inlines = [AssignmentLessonInline]


@admin.register(AssignmentSubmission)
class AssignmentSubmissionAdmin(admin.ModelAdmin):
    list_display = ('assignment', 'student', 'lesson', 'status', 'score', 'submitted_at')
    list_filter = ('status',)
    search_fields = ('assignment__title', 'student__nickname', 'lesson__title')
