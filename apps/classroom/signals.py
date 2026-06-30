"""Signals — classroom listens to learning, never the other way around."""
from django.dispatch import receiver

from learning.signals import lesson_completed

from .services import auto_grade_lesson_completion


@receiver(lesson_completed)
def _on_lesson_completed(sender, student, lesson, score, **kwargs):
    auto_grade_lesson_completion(student, lesson, score)
