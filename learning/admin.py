from django.contrib import admin

from .models import (
    Badge,
    CoursePath,
    Dungeon,
    DungeonChest,
    DungeonItem,
    DungeonStage,
    Lesson,
    Module,
    StudentBadge,
    StudentDungeonChest,
    StudentDungeonItem,
    StudentDungeonProgress,
    StudentLessonProgress,
    StudentProfile,
)


class ModuleInline(admin.TabularInline):
    model = Module
    extra = 1


class LessonInline(admin.TabularInline):
    model = Lesson
    extra = 1


class DungeonStageInline(admin.TabularInline):
    model = DungeonStage
    extra = 1


class DungeonChestInline(admin.TabularInline):
    model = DungeonChest
    extra = 1

# ... existing admin registrations ...

@admin.register(Dungeon)
class DungeonAdmin(admin.ModelAdmin):
    list_display = ('title', 'difficulty', 'recommended_level', 'xp_reward', 'is_active', 'order')
    list_filter = ('difficulty', 'is_active')
    search_fields = ('title', 'subtitle', 'description')
    inlines = [DungeonStageInline, DungeonChestInline]


@admin.register(DungeonChest)
class DungeonChestAdmin(admin.ModelAdmin):
    list_display = ('name', 'dungeon', 'xp_reward', 'drop_rate', 'order')
    list_filter = ('dungeon',)
    search_fields = ('name', 'description')


@admin.register(DungeonItem)
class DungeonItemAdmin(admin.ModelAdmin):
    list_display = ('name', 'item_type', 'value', 'is_active')
    list_filter = ('item_type', 'is_active')
    search_fields = ('name', 'description')


@admin.register(StudentDungeonItem)
class StudentDungeonItemAdmin(admin.ModelAdmin):
    list_display = ('student', 'item', 'quantity')


@admin.register(StudentDungeonChest)
class StudentDungeonChestAdmin(admin.ModelAdmin):
    list_display = ('student', 'chest', 'claimed_at')
