"""Inject account status flags into all templates.

Keeps the navbar / banner code free of ``hasattr`` dances.
"""
from . import services


def account_status(request):
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'is_email_verified': False, 'needs_email_verification': False}

    verified = services.is_verified(user)
    return {
        'is_email_verified': verified,
        # We only nag users who have an email; missing-email is a separate problem.
        'needs_email_verification': bool(user.email) and not verified,
    }
