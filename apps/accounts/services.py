"""Account-lifecycle services.

Token strategy:
- Verification tokens are *signed values*, not DB rows. We sign the user
  id + a timestamp using ``django.core.signing`` and the long-lived
  ``SECRET_KEY``. ``loads(..., max_age=TTL)`` does both validation and
  expiry in one shot.
- The DB-side ``EmailVerification`` row stores only terminal state
  (verified_at, cooldown timestamps) — never the token itself.

This keeps the surface small and means we never need to clean up an
unbounded token table.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import EmailVerification


User = get_user_model()

_SALT = 'apps.accounts.email-verify'
_SALT_EMAIL_CHANGE = 'apps.accounts.email-change'


class VerificationError(Exception):
    """Raised when a token is invalid or the verification cannot proceed."""


class EmailChangeError(Exception):
    """Raised when an email-change request can't be satisfied."""


class CooldownError(Exception):
    """Raised when resend is requested before cooldown elapses.

    ``retry_after`` (seconds) is provided so the view can render
    a "wait N seconds" message rather than 500.
    """
    def __init__(self, retry_after: int):
        super().__init__(f'Please retry in {retry_after}s')
        self.retry_after = retry_after


@dataclass
class SendResult:
    sent: bool
    skipped_reason: Optional[str] = None  # 'already_verified' / 'no_email' / 'cooldown'


# ---------------------------------------------------------------------------
# Verification model accessor
# ---------------------------------------------------------------------------

def get_or_create_verification(user) -> EmailVerification:
    obj, _ = EmailVerification.objects.get_or_create(user=user)
    return obj


def is_verified(user) -> bool:
    """Safe check that handles users without an EmailVerification row."""
    if not getattr(user, 'is_authenticated', False):
        return False
    record = getattr(user, 'email_verification', None)
    return record is not None and record.is_verified


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------

def make_verification_token(user) -> str:
    return signing.dumps({'uid': user.pk}, salt=_SALT)


def parse_verification_token(token: str) -> int:
    """Return the user id encoded in a token. Raises VerificationError on
    invalid signature or expiry.
    """
    try:
        data = signing.loads(token, salt=_SALT, max_age=settings.EMAIL_VERIFICATION_TTL)
    except signing.SignatureExpired as exc:
        raise VerificationError('验证链接已过期，请重新申请。') from exc
    except signing.BadSignature as exc:
        raise VerificationError('验证链接无效或已被改动。') from exc
    if not isinstance(data, dict) or 'uid' not in data:
        raise VerificationError('验证链接格式不正确。')
    return int(data['uid'])


# ---------------------------------------------------------------------------
# Send + verify
# ---------------------------------------------------------------------------

def send_verification_email(user, *, force: bool = False) -> SendResult:
    """Send a verification email. Idempotent unless ``force=True``.

    Returns a structured ``SendResult`` so the caller can render a
    user-friendly message ("we sent it" / "you're already verified" /
    "no email on file"). Raises ``CooldownError`` if the user is rate-limited.
    """
    if not user.email:
        return SendResult(sent=False, skipped_reason='no_email')

    record = get_or_create_verification(user)
    if record.is_verified:
        return SendResult(sent=False, skipped_reason='already_verified')

    if not force and record.last_sent_at is not None:
        elapsed = (timezone.now() - record.last_sent_at).total_seconds()
        if elapsed < settings.EMAIL_RESEND_COOLDOWN:
            raise CooldownError(retry_after=int(settings.EMAIL_RESEND_COOLDOWN - elapsed))

    token = make_verification_token(user)
    verify_path = reverse('verify_email', args=[token])
    verify_url = f'{settings.SITE_URL}{verify_path}'

    ctx = {
        'user': user,
        'verify_url': verify_url,
        'site_name': settings.SITE_NAME,
        'ttl_hours': settings.EMAIL_VERIFICATION_TTL // 3600,
    }
    subject = f'{settings.EMAIL_SUBJECT_PREFIX}验证你的邮箱'
    text_body = render_to_string('accounts/email/verify_email.txt', ctx)
    html_body = render_to_string('accounts/email/verify_email.html', ctx)

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    msg.attach_alternative(html_body, 'text/html')
    msg.send(fail_silently=False)

    record.mark_sent()
    return SendResult(sent=True)


def verify_email_with_token(token: str):
    """Look up the user from a signed token and mark their email verified.

    Returns the verified ``User`` on success; raises ``VerificationError``
    otherwise.
    """
    user_id = parse_verification_token(token)
    try:
        user = User.objects.get(pk=user_id)
    except User.DoesNotExist as exc:
        raise VerificationError('账号已不存在。') from exc
    record = get_or_create_verification(user)
    record.mark_verified()
    return user


# ---------------------------------------------------------------------------
# Email change flow
# ---------------------------------------------------------------------------

def _send_email_change_notice(user, old_email: str, new_email: str) -> None:
    """Notify the OLD mailbox that the account email is being changed.

    Best-effort: failure here MUST NOT abort the change. The point is
    audit trail / fraud detection ("not you? go reset password now").
    """
    try:
        ctx = {
            'user': user,
            'old_email': old_email,
            'new_email': new_email,
            'site_name': settings.SITE_NAME,
            'site_url': settings.SITE_URL,
        }
        subject = f'{settings.EMAIL_SUBJECT_PREFIX}账号邮箱已变更通知'
        text_body = render_to_string('accounts/email/email_changed_notice.txt', ctx)
        html_body = render_to_string('accounts/email/email_changed_notice.html', ctx)
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[old_email],
        )
        msg.attach_alternative(html_body, 'text/html')
        msg.send(fail_silently=True)  # truly best-effort
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception(
            'email-change notice to old mailbox failed for user=%s', user.pk,
        )


def request_email_change(user, *, new_email: str, current_password: str) -> str:
    """Step 1 of email change: send a confirmation link to the new mailbox.

    Validates the password and uniqueness, then mails a signed token to
    ``new_email`` containing ``(uid, new_email)``. Until that link is
    clicked, ``user.email`` is unchanged.

    Returns the new_email (normalised) for the view to display. Raises
    ``EmailChangeError`` with a user-safe message on any failure.
    """
    new_email = (new_email or '').strip().lower()
    if not new_email:
        raise EmailChangeError('请输入新邮箱。')
    if new_email == (user.email or '').lower():
        raise EmailChangeError('新邮箱和当前邮箱相同。')
    if not user.check_password(current_password or ''):
        raise EmailChangeError('当前密码不正确。')
    if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
        raise EmailChangeError('该邮箱已被其他账号使用。')

    token = signing.dumps(
        {'uid': user.pk, 'new': new_email},
        salt=_SALT_EMAIL_CHANGE,
    )
    confirm_path = reverse('confirm_email_change', args=[token])
    confirm_url = f'{settings.SITE_URL}{confirm_path}'

    ctx = {
        'user': user,
        'old_email': user.email,
        'new_email': new_email,
        'confirm_url': confirm_url,
        'site_name': settings.SITE_NAME,
        'ttl_hours': settings.EMAIL_VERIFICATION_TTL // 3600,
    }
    subject = f'{settings.EMAIL_SUBJECT_PREFIX}确认新邮箱'
    text_body = render_to_string('accounts/email/confirm_email_change.txt', ctx)
    html_body = render_to_string('accounts/email/confirm_email_change.html', ctx)
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[new_email],
    )
    msg.attach_alternative(html_body, 'text/html')
    msg.send(fail_silently=False)
    return new_email


def confirm_email_change(token: str):
    """Step 2 of email change: apply the change from a signed token.

    Returns the user on success, ``(user, old_email, new_email)`` so the
    view can fire a notice email to the old mailbox. Raises
    ``EmailChangeError`` on bad token / collision.
    """
    try:
        data = signing.loads(
            token,
            salt=_SALT_EMAIL_CHANGE,
            max_age=settings.EMAIL_VERIFICATION_TTL,
        )
    except signing.SignatureExpired as exc:
        raise EmailChangeError('换绑链接已过期，请重新发起。') from exc
    except signing.BadSignature as exc:
        raise EmailChangeError('换绑链接无效或已被改动。') from exc

    if not isinstance(data, dict) or 'uid' not in data or 'new' not in data:
        raise EmailChangeError('换绑链接格式不正确。')
    uid = int(data['uid'])
    new_email = data['new']

    try:
        user = User.objects.get(pk=uid)
    except User.DoesNotExist as exc:
        raise EmailChangeError('账号已不存在。') from exc

    # Re-check uniqueness at confirmation time (race: someone else may have
    # registered with this email between request and confirm).
    if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
        raise EmailChangeError('该邮箱已被其他账号占用，请换一个再试。')

    old_email = user.email
    user.email = new_email
    user.save(update_fields=['email'])

    # The token itself proves ownership of the new mailbox — mark verified.
    record = get_or_create_verification(user)
    record.reset_to_verified()

    _send_email_change_notice(user, old_email=old_email, new_email=new_email)
    return user, old_email, new_email
