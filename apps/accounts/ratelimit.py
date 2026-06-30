"""Friendly wrappers around django-ratelimit.

Why not just use ``@ratelimit(block=True)``? Because Django's stock
``Ratelimited`` exception renders an ugly 429 page. For the user this is
a *form-submission failure*, not an HTTP error, so we want:

- A flash message ("操作过于频繁，请稍后再试。")
- A redirect back to the page they came from
- Logging for ops

This module gives a single decorator that wraps any view with one or
more ratelimit rules and short-circuits with the friendly UX.
"""
from __future__ import annotations

import functools
import logging
from typing import Callable, Iterable

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django_ratelimit.core import is_ratelimited


logger = logging.getLogger(__name__)


def _ratelimited_response(request, redirect_to: str):
    messages.error(request, '操作过于频繁，请稍后再试。')
    logger.warning(
        'ratelimit_hit path=%s ip=%s user=%s',
        request.path,
        request.META.get('REMOTE_ADDR'),
        getattr(request.user, 'pk', None),
    )
    next_url = request.META.get('HTTP_REFERER')
    if next_url:
        return HttpResponseRedirect(next_url)
    return redirect(redirect_to)


def limit(
    rules: Iterable[dict],
    redirect_to: str = 'home',
    methods: Iterable[str] = ('POST',),
):
    """Apply one or more ratelimit rules to a view.

    Each rule is a dict matching django_ratelimit.core.is_ratelimited:
        {'key': 'ip' | 'user' | 'post:email' | callable, 'rate': '5/m'}

    If *any* rule trips, the view short-circuits with a redirect + flash.
    """
    methods_set = {m.upper() for m in methods}

    def _decorator(view: Callable) -> Callable:
        @functools.wraps(view)
        def _wrapped(request, *args, **kwargs):
            if request.method in methods_set:
                for rule in rules:
                    limited = is_ratelimited(
                        request=request,
                        group=f'{view.__module__}.{view.__name__}',
                        fn=view,
                        key=rule['key'],
                        rate=rule['rate'],
                        method=request.method,
                        increment=True,
                    )
                    if limited:
                        return _ratelimited_response(request, redirect_to)
            return view(request, *args, **kwargs)
        return _wrapped
    return _decorator


# Common key extractors -----------------------------------------------------

def post_field(field_name: str) -> Callable:
    """Build a key function that reads a POST field (e.g. username, email).

    Falls back to IP if the field is missing — better to over-limit than
    leave a hole.
    """
    def _key(group, request):
        value = (request.POST.get(field_name) or '').strip().lower()
        return value or request.META.get('REMOTE_ADDR', '')
    return _key
