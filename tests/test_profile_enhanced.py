"""Tests for the enhanced profile page: email change, password change,
sectioned form dispatch, teacher profile editing.
"""
import pytest
from django.contrib.auth.models import User
from django.core import mail, signing
from django.test import Client
from django.urls import reverse

from apps.accounts import services as accounts
from apps.accounts.models import EmailVerification
from apps.classroom import services as classroom_services
from learning.services import get_or_create_student


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def user_with_email(db):
    u = User.objects.create_user(
        username='alice', password='pw-12345',
        email='alice@example.com',
    )
    get_or_create_student(u)
    return u


@pytest.fixture
def logged_in(user_with_email):
    c = Client()
    c.login(username='alice', password='pw-12345')
    return c, user_with_email


@pytest.fixture
def teacher_user(db):
    u = User.objects.create_user(
        username='bob', password='pw-12345', email='bob@example.com',
    )
    classroom_services.get_or_create_teacher(u, display_name='Bob')
    return u


# ---------------------------------------------------------------------------
# Email change service
# ---------------------------------------------------------------------------

def test_request_email_change_sends_to_new_mailbox(user_with_email):
    new = accounts.request_email_change(
        user_with_email, new_email='alice2@example.com', current_password='pw-12345',
    )
    assert new == 'alice2@example.com'
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.to == ['alice2@example.com']
    assert 'email-change/confirm' in msg.body
    # Crucially the actual user.email has NOT changed yet.
    user_with_email.refresh_from_db()
    assert user_with_email.email == 'alice@example.com'


def test_request_email_change_wrong_password(user_with_email):
    with pytest.raises(accounts.EmailChangeError) as ei:
        accounts.request_email_change(
            user_with_email, new_email='new@example.com', current_password='wrong',
        )
    assert '密码' in str(ei.value)


def test_request_email_change_same_email_rejected(user_with_email):
    with pytest.raises(accounts.EmailChangeError) as ei:
        accounts.request_email_change(
            user_with_email, new_email='alice@example.com', current_password='pw-12345',
        )
    assert '相同' in str(ei.value)


def test_request_email_change_collision_rejected(user_with_email, db):
    User.objects.create_user(username='other', password='pw', email='busy@example.com')
    with pytest.raises(accounts.EmailChangeError) as ei:
        accounts.request_email_change(
            user_with_email, new_email='busy@example.com', current_password='pw-12345',
        )
    assert '已被' in str(ei.value)


def test_confirm_email_change_applies_and_marks_verified(user_with_email):
    accounts.request_email_change(
        user_with_email, new_email='new@example.com', current_password='pw-12345',
    )
    # The confirm token was placed in the email body URL. Extract it.
    msg = mail.outbox[0]
    import re
    m = re.search(r'/email-change/confirm/([^/\s"<>]+)/', msg.body)
    assert m, f'no token in body: {msg.body!r}'
    token = m.group(1)

    user, old_email, new_email = accounts.confirm_email_change(token)
    assert user.pk == user_with_email.pk
    assert old_email == 'alice@example.com'
    assert new_email == 'new@example.com'

    user.refresh_from_db()
    assert user.email == 'new@example.com'
    record = EmailVerification.objects.get(user=user)
    assert record.is_verified


def test_confirm_email_change_sends_notice_to_old_mailbox(user_with_email):
    accounts.request_email_change(
        user_with_email, new_email='new@example.com', current_password='pw-12345',
    )
    mail.outbox.clear()  # drop the request mail
    # Build the token directly (faster than parsing)
    token = signing.dumps(
        {'uid': user_with_email.pk, 'new': 'new@example.com'},
        salt='apps.accounts.email-change',
    )
    accounts.confirm_email_change(token)
    # Notice goes to old mailbox
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ['alice@example.com']


def test_confirm_email_change_bad_token():
    with pytest.raises(accounts.EmailChangeError):
        accounts.confirm_email_change('garbage')


def test_confirm_email_change_race_collision(user_with_email, db):
    """If someone else grabs the email between request and confirm, we abort."""
    token = signing.dumps(
        {'uid': user_with_email.pk, 'new': 'taken@example.com'},
        salt='apps.accounts.email-change',
    )
    User.objects.create_user(username='gotcha', password='pw', email='taken@example.com')
    with pytest.raises(accounts.EmailChangeError) as ei:
        accounts.confirm_email_change(token)
    assert '占用' in str(ei.value)


# ---------------------------------------------------------------------------
# Email change views
# ---------------------------------------------------------------------------

def test_email_change_form_requires_login():
    resp = Client().get(reverse('request_email_change'))
    assert resp.status_code == 302
    assert reverse('login') in resp['Location']


def test_email_change_form_post_success_redirects_to_profile(logged_in):
    c, _ = logged_in
    resp = c.post(reverse('request_email_change'), {
        'new_email': 'fresh@example.com',
        'current_password': 'pw-12345',
    })
    assert resp.status_code == 302
    assert resp['Location'] == reverse('profile')
    assert len(mail.outbox) == 1


def test_email_change_form_post_wrong_password_shows_error(logged_in):
    c, _ = logged_in
    resp = c.post(reverse('request_email_change'), {
        'new_email': 'fresh@example.com',
        'current_password': 'WRONG',
    })
    assert resp.status_code == 200
    # The error message includes "密码"
    assert '密码'.encode('utf-8') in resp.content
    assert mail.outbox == []


def test_email_change_confirm_view_success(logged_in):
    c, user = logged_in
    accounts.request_email_change(
        user, new_email='final@example.com', current_password='pw-12345',
    )
    import re
    m = re.search(r'/email-change/confirm/([^/\s"<>]+)/', mail.outbox[0].body)
    token = m.group(1)
    resp = c.get(reverse('confirm_email_change', args=[token]))
    assert resp.status_code == 200
    assert '换绑成功'.encode('utf-8') in resp.content


def test_email_change_confirm_view_failure_renders_error():
    resp = Client().get(reverse('confirm_email_change', args=['garbage']))
    assert resp.status_code == 200
    assert '换绑失败'.encode('utf-8') in resp.content


# ---------------------------------------------------------------------------
# Password change
# ---------------------------------------------------------------------------

def test_password_change_form_renders(logged_in):
    c, _ = logged_in
    resp = c.get(reverse('password_change'))
    assert resp.status_code == 200
    assert '修改密码'.encode('utf-8') in resp.content


def test_password_change_form_requires_login():
    resp = Client().get(reverse('password_change'))
    assert resp.status_code == 302


def test_password_change_updates_password(logged_in):
    c, user = logged_in
    resp = c.post(reverse('password_change'), {
        'old_password': 'pw-12345',
        'new_password1': 'NewS3cret-Pass!',
        'new_password2': 'NewS3cret-Pass!',
    })
    assert resp.status_code == 302
    assert resp['Location'] == reverse('password_change_done')
    user.refresh_from_db()
    assert user.check_password('NewS3cret-Pass!')


def test_password_change_done_page_renders(logged_in):
    c, _ = logged_in
    resp = c.get(reverse('password_change_done'))
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Profile sections
# ---------------------------------------------------------------------------

def test_profile_renders_account_section_for_unverified_user(logged_in):
    c, _ = logged_in
    resp = c.get(reverse('profile'))
    assert resp.status_code == 200
    body = resp.content
    assert b'alice@example.com' in body
    assert '未验证'.encode('utf-8') in body
    assert '换绑邮箱'.encode('utf-8') in body
    assert '修改密码'.encode('utf-8') in body


def test_profile_renders_verified_chip_when_verified(logged_in):
    c, user = logged_in
    accounts.get_or_create_verification(user).mark_verified()
    resp = c.get(reverse('profile'))
    assert '已验证'.encode('utf-8') in resp.content


def test_profile_student_section_submit_saves_changes(logged_in):
    c, user = logged_in
    resp = c.post(reverse('profile'), {
        'section': 'student',
        'nickname': '新昵称',
        'school': '清华',
        'major': 'CS',
        'bio': '热爱学习',
    }, follow=True)
    assert resp.status_code == 200
    user.refresh_from_db()
    student = user.studentprofile_set.first() if hasattr(user, 'studentprofile_set') else None
    if student is None:
        from learning.models import StudentProfile
        student = StudentProfile.objects.get(user=user)
    assert student.nickname == '新昵称'


def test_profile_teacher_section_renders_and_saves(db):
    user = User.objects.create_user(
        username='teach', password='pw-12345', email='teach@example.com',
    )
    classroom_services.get_or_create_teacher(user, display_name='Old Name')
    get_or_create_student(user)
    c = Client()
    c.login(username='teach', password='pw-12345')

    # GET renders the teacher section
    resp = c.get(reverse('profile'))
    assert '教师资料'.encode('utf-8') in resp.content

    # POST saves teacher fields
    resp = c.post(reverse('profile'), {
        'section': 'teacher',
        'display_name': 'Prof. New',
        'school': 'MIT',
        'department': 'AI Lab',
        'bio': 'Hello.',
    }, follow=True)
    assert resp.status_code == 200
    user.teacher_profile.refresh_from_db()
    assert user.teacher_profile.display_name == 'Prof. New'
    assert user.teacher_profile.school == 'MIT'


def test_profile_teacher_section_hidden_for_non_teacher(logged_in):
    c, _ = logged_in
    resp = c.get(reverse('profile'))
    assert '教师资料'.encode('utf-8') not in resp.content


def test_profile_unknown_section_shows_error(logged_in):
    c, _ = logged_in
    resp = c.post(reverse('profile'), {'section': 'bogus'}, follow=True)
    assert resp.status_code == 200
    # Renders profile page back (no exception)
    assert b'alice@example.com' in resp.content
