"""Role identification + access decorators.

Role detection uses ``TeacherProfile`` existence as the source of truth —
no group / flag indirection. If a user has both a ``TeacherProfile`` and
a ``StudentProfile``, they are *both* a teacher and a student (e.g. a
teaching assistant).
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect


def is_teacher(user) -> bool:
    return user.is_authenticated and hasattr(user, 'teacher_profile')


def is_student(user) -> bool:
    if not user.is_authenticated:
        return False
    # Student profiles created lazily; treat any authenticated non-teacher
    # as a default student. Explicit profile presence is also accepted.
    return True


def get_teacher(user):
    """Return TeacherProfile or None — never raises."""
    return getattr(user, 'teacher_profile', None)


def teacher_required(view_func):
    """403 if user is not a teacher; redirects unauthenticated to login."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not is_teacher(request.user):
            return HttpResponseForbidden('此页面仅教师可访问。请先申请教师身份。')
        return view_func(request, *args, **kwargs)

    return _wrapped


def student_required(view_func):
    """Redirect anonymous to login; let any authenticated user through."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        return view_func(request, *args, **kwargs)

    return _wrapped
