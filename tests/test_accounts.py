"""Email verification + password reset coverage."""
import pytest
from django.contrib.auth.models import User
from django.core import mail, signing
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import services as account_services
from apps.accounts.models import EmailVerification


@pytest.fixture
def user(db):
    return User.objects.create_user(
        username='alice', password='pw-12345',
        email='alice@example.com',
    )


# ---------------------------------------------------------------------------
# Service-level
# ---------------------------------------------------------------------------

def test_make_and_parse_token_roundtrip(user):
    token = account_services.make_verification_token(user)
    uid = account_services.parse_verification_token(token)
    assert uid == user.pk


def test_parse_token_bad_signature_raises():
    with pytest.raises(account_services.VerificationError):
        account_services.parse_verification_token('not.a.real.token')


def test_parse_token_expired_raises(user, settings):
    """TTL=0 means any token is considered expired immediately."""
    token = signing.dumps({'uid': user.pk}, salt='apps.accounts.email-verify')
    settings.EMAIL_VERIFICATION_TTL = 0
    with pytest.raises(account_services.VerificationError):
        account_services.parse_verification_token(token)


def test_send_verification_email_records_send(user):
    result = account_services.send_verification_email(user)
    assert result.sent is True
    assert len(mail.outbox) == 1

    msg = mail.outbox[0]
    assert user.email in msg.to
    # Both plain and HTML parts present
    assert any('text/html' in (alt[1] or '') for alt in msg.alternatives)

    record = EmailVerification.objects.get(user=user)
    assert record.last_sent_at is not None
    assert record.send_count == 1


def test_send_verification_email_skipped_when_verified(user):
    record = account_services.get_or_create_verification(user)
    record.mark_verified()
    result = account_services.send_verification_email(user)
    assert result.sent is False
    assert result.skipped_reason == 'already_verified'
    assert mail.outbox == []


def test_send_verification_email_no_email(db):
    user = User.objects.create_user(username='nomail', password='pw-12345')
    result = account_services.send_verification_email(user)
    assert result.sent is False
    assert result.skipped_reason == 'no_email'


def test_resend_cooldown_blocks_rapid_repeat(user, settings):
    settings.EMAIL_RESEND_COOLDOWN = 300
    account_services.send_verification_email(user)
    with pytest.raises(account_services.CooldownError) as excinfo:
        account_services.send_verification_email(user)
    assert excinfo.value.retry_after > 0
    assert excinfo.value.retry_after <= 300


def test_resend_cooldown_can_be_forced(user, settings):
    settings.EMAIL_RESEND_COOLDOWN = 300
    account_services.send_verification_email(user)
    result = account_services.send_verification_email(user, force=True)
    assert result.sent is True
    assert len(mail.outbox) == 2


def test_verify_with_token_marks_verified(user):
    token = account_services.make_verification_token(user)
    verified = account_services.verify_email_with_token(token)
    assert verified.pk == user.pk
    record = EmailVerification.objects.get(user=user)
    assert record.is_verified is True


# ---------------------------------------------------------------------------
# Verification HTTP layer
# ---------------------------------------------------------------------------

def test_verify_view_renders_success(user):
    token = account_services.make_verification_token(user)
    resp = Client().get(reverse('verify_email', args=[token]))
    assert resp.status_code == 200
    assert b'\xe9\xaa\x8c\xe8\xaf\x81\xe6\x88\x90\xe5\x8a\x9f' in resp.content  # "验证成功"


def test_verify_view_renders_failure_on_bad_token():
    resp = Client().get(reverse('verify_email', args=['garbage']))
    assert resp.status_code == 200
    assert b'\xe9\xaa\x8c\xe8\xaf\x81\xe5\xa4\xb1\xe8\xb4\xa5' in resp.content  # "验证失败"


def test_resend_requires_login():
    resp = Client().post(reverse('resend_verification'))
    assert resp.status_code == 302
    assert reverse('login') in resp['Location']


def test_resend_sends_when_logged_in(user):
    c = Client()
    c.login(username='alice', password='pw-12345')
    resp = c.post(reverse('resend_verification'))
    assert resp.status_code == 302
    assert len(mail.outbox) == 1


# ---------------------------------------------------------------------------
# Register flows trigger verification email
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_student_register_sends_verification_email():
    c = Client()
    resp = c.post(reverse('register'), {
        'username': 'newstudent',
        'email': 'new@example.com',
        'nickname': '小新',
        'password1': 'CorrectHorseBatteryStaple1',
        'password2': 'CorrectHorseBatteryStaple1',
    }, follow=True)
    assert resp.status_code == 200
    assert User.objects.filter(username='newstudent').exists()
    assert len(mail.outbox) == 1
    assert 'new@example.com' in mail.outbox[0].to


@pytest.mark.django_db
def test_student_register_rejects_duplicate_email():
    User.objects.create_user(username='preexisting', password='pw', email='taken@example.com')
    c = Client()
    resp = c.post(reverse('register'), {
        'username': 'newstudent',
        'email': 'taken@example.com',
        'nickname': '小新',
        'password1': 'CorrectHorseBatteryStaple1',
        'password2': 'CorrectHorseBatteryStaple1',
    })
    assert resp.status_code == 200
    assert b'\xe5\xb7\xb2\xe6\xb3\xa8\xe5\x86\x8c' in resp.content  # "已注册"


@pytest.mark.django_db
def test_teacher_register_sends_verification_email():
    c = Client()
    resp = c.post(reverse('teacher_register'), {
        'username': 'newteacher',
        'email': 'teacher@example.com',
        'display_name': 'Ms. New',
        'password1': 'CorrectHorseBatteryStaple1',
        'password2': 'CorrectHorseBatteryStaple1',
    }, follow=True)
    assert resp.status_code == 200
    assert len(mail.outbox) == 1


# ---------------------------------------------------------------------------
# Password reset flow
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_password_reset_request_sends_email_for_known_user(user):
    c = Client()
    resp = c.post(reverse('password_reset'), {'email': user.email})
    assert resp.status_code == 302  # redirects to password_reset_done
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert user.email in msg.to
    assert 'password-reset/confirm' in msg.body


@pytest.mark.django_db
def test_password_reset_silent_for_unknown_email():
    c = Client()
    resp = c.post(reverse('password_reset'), {'email': 'ghost@example.com'})
    # Django returns 302 even for unknown emails (avoids account enumeration)
    assert resp.status_code == 302
    assert mail.outbox == []


@pytest.mark.django_db
def test_password_reset_done_page_renders():
    resp = Client().get(reverse('password_reset_done'))
    assert resp.status_code == 200


@pytest.mark.django_db
def test_password_reset_complete_page_renders():
    resp = Client().get(reverse('password_reset_complete'))
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Banner context processor
# ---------------------------------------------------------------------------

def test_context_processor_anon_shows_no_banner():
    from apps.accounts.context_processors import account_status
    class _Req:
        user = None
    ctx = account_status(_Req())
    assert ctx['needs_email_verification'] is False
    assert ctx['is_email_verified'] is False


def test_context_processor_logged_in_unverified(user):
    c = Client()
    c.login(username='alice', password='pw-12345')
    resp = c.get(reverse('home'))
    assert resp.context['needs_email_verification'] is True
    assert resp.context['is_email_verified'] is False


def test_context_processor_verified_user_no_banner(user):
    account_services.get_or_create_verification(user).mark_verified()
    c = Client()
    c.login(username='alice', password='pw-12345')
    resp = c.get(reverse('home'))
    assert resp.context['needs_email_verification'] is False
    assert resp.context['is_email_verified'] is True


# ---------------------------------------------------------------------------
# Management command
# ---------------------------------------------------------------------------

def test_send_test_email_command(db):
    from django.core.management import call_command
    from io import StringIO
    out = StringIO()
    call_command('send_test_email', '--to', 'ops@example.com', stdout=out)
    assert 'ops@example.com' in out.getvalue()
    assert len(mail.outbox) == 1
    assert 'ops@example.com' in mail.outbox[0].to
