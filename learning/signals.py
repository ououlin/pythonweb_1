"""Outbound signals — domain events other apps can subscribe to.

Adding a signal here is a *deliberate* contract — once another app
listens to it, the payload becomes a public surface. Add fields, don't
remove or rename them.
"""
from django.dispatch import Signal


# Sent by ``services.complete_lesson_for_student`` after a lesson flips
# to completed. Kwargs:
#   - student (learning.StudentProfile)
#   - lesson  (learning.Lesson)
#   - score   (int, 0-100)
#   - is_new  (bool, True on first completion; emitted only when True)
lesson_completed = Signal()
