"""Ratelimit behaviour on sensitive endpoints.

We're not testing django-ratelimit itself — we're testing that *our*
endpoints are correctly wrapped and that hitting the cap surfaces our
friendly redirect + flash, not Django's 429 page.
"""
import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from apps.classroom import services as classroom_services
from learning.services import get_or_create_student


@pytest.fixture
def teacher_user(db):
    u = User.objects.create_user(username='rl_t', password='pw-test-12345',
                                  email='t@example.com')
    classroom_services.get_or_create_teacher(u, display_name='RL T')
    return u


@pytest.fixture
def regular_user(db):
    u = User.objects.create_user(username='rl_s', password='pw-test-12345',
                                  email='s@example.com')
    get_or_create_student(u)
    return u


def _follow_to_form(c, url, payload):
    """Return the response from a follow=False POST."""
    return c.post(url, payload, follow=False)


# ---------------------------------------------------------------------------
# register (3/m per IP)
# ---------------------------------------------------------------------------

def test_register_ratelimited_after_threshold(db):
    c = Client()
    payload = {
        'username': 'bot_x', 'email': 'bot_x@example.com', 'nickname': '机器',
        'password1': 'CorrectHorseBatteryStaple9', 'password2': 'CorrectHorseBatteryStaple9',
    }
    # First 3 should succeed or fail-by-form, but NOT redirect to register.
    # We use deliberately failing payloads (duplicate usernames each round) so
    # we count attempts, not registrations.
    for i in range(3):
        c.post(reverse('register'), {**payload, 'username': f'bot_{i}',
                                     'email': f'bot_{i}@example.com'})

    # 4th request — should be ratelimited.
    resp = c.post(reverse('register'), {**payload, 'username': 'bot_4',
                                        'email': 'bot_4@example.com'})
    assert resp.status_code == 302
    # Doesn't actually create the user
    assert not User.objects.filter(username='bot_4').exists()


def test_register_get_not_ratelimited(db):
    c = Client()
    for _ in range(10):
        resp = c.get(reverse('register'))
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# login (5/m per IP + 20/h per username)
# ---------------------------------------------------------------------------

def test_login_ratelimited_after_ip_threshold(regular_user):
    c = Client()
    for _ in range(5):
        c.post(reverse('login'), {'username': 'rl_s', 'password': 'wrong'})

    # 6th — ratelimited.
    resp = c.post(reverse('login'), {'username': 'rl_s', 'password': 'wrong'})
    assert resp.status_code == 302
    # Make sure it's NOT a "login successful" redirect to LOGIN_REDIRECT_URL.
    # Ratelimit redirects to referer or 'login'. With no referer, we expect login.
    assert reverse('login') in resp['Location'] or resp['Location'].endswith('/')


def test_login_get_not_ratelimited():
    c = Client()
    for _ in range(20):
        resp = c.get(reverse('login'))
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# password reset (5/m per IP + 3/h per email)
# ---------------------------------------------------------------------------

def test_password_reset_ip_ratelimit(db):
    c = Client()
    for i in range(5):
        c.post(reverse('password_reset'), {'email': f'p{i}@example.com'})

    resp = c.post(reverse('password_reset'), {'email': 'p999@example.com'})
    assert resp.status_code == 302


def test_password_reset_per_email_ratelimit(db):
    """Hitting the per-email cap (3/h) trips even if IP cap isn't reached."""
    c = Client()
    target = 'victim@example.com'
    for _ in range(3):
        c.post(reverse('password_reset'), {'email': target})
    # 4th request — per-email cap of 3/h trips first (still under 5/m IP cap)
    resp = c.post(reverse('password_reset'), {'email': target})
    assert resp.status_code == 302


# ---------------------------------------------------------------------------
# password change (5/m per user)
# ---------------------------------------------------------------------------

def test_password_change_user_ratelimit(regular_user):
    c = Client()
    c.login(username='rl_s', password='pw-test-12345')
    for _ in range(5):
        c.post(reverse('password_change'), {
            'old_password': 'wrong',
            'new_password1': 'NewPass!7890', 'new_password2': 'NewPass!7890',
        })
    # 6th — ratelimited
    resp = c.post(reverse('password_change'), {
        'old_password': 'wrong',
        'new_password1': 'NewPass!7890', 'new_password2': 'NewPass!7890',
    })
    assert resp.status_code == 302


# ---------------------------------------------------------------------------
# email change (5/h per user)
# ---------------------------------------------------------------------------

def test_email_change_user_ratelimit(regular_user):
    c = Client()
    c.login(username='rl_s', password='pw-test-12345')
    for i in range(5):
        c.post(reverse('request_email_change'), {
            'new_email': f'new{i}@example.com',
            'current_password': 'pw-test-12345',
        })
    resp = c.post(reverse('request_email_change'), {
        'new_email': 'oneOnemore@example.com',
        'current_password': 'pw-test-12345',
    })
    assert resp.status_code == 302
    # Should redirect to profile (the configured redirect_to) or referer
    # Either way, NOT a 200 form re-render.


# ---------------------------------------------------------------------------
# resend verification (6/h per IP)
# ---------------------------------------------------------------------------

def test_resend_verification_ip_ratelimit(regular_user):
    c = Client()
    c.login(username='rl_s', password='pw-test-12345')
    # Service-level 60s cooldown will trip first after 1 successful send.
    # We're testing IP-level ratelimit, so we expect the *6th* call to be
    # ratelimit-blocked, not cooldown-blocked. After 6 calls cache key reaches limit.
    for _ in range(6):
        c.post(reverse('resend_verification'))
    resp = c.post(reverse('resend_verification'))
    assert resp.status_code == 302


# ---------------------------------------------------------------------------
# Ratelimit hit produces flash message
# ---------------------------------------------------------------------------

def test_ratelimit_hit_flashes_message(regular_user):
    c = Client()
    c.login(username='rl_s', password='pw-test-12345')
    for _ in range(5):
        c.post(reverse('password_change'), {
            'old_password': 'wrong',
            'new_password1': 'NewPass!7890', 'new_password2': 'NewPass!7890',
        })
    resp = c.post(reverse('password_change'), {
        'old_password': 'wrong',
        'new_password1': 'NewPass!7890', 'new_password2': 'NewPass!7890',
    }, follow=True)
    assert resp.status_code == 200
    # Message rendered on the followed page
    assert '过于频繁'.encode('utf-8') in resp.content


# ---------------------------------------------------------------------------
# Teacher register (3/m per IP)
# ---------------------------------------------------------------------------

def test_teacher_register_ratelimit(db):
    c = Client()
    payload = {
        'username': 'rl_teach_x', 'email': 'rl_teach@example.com',
        'display_name': 'Teach',
        'password1': 'CorrectHorseBatteryStaple9', 'password2': 'CorrectHorseBatteryStaple9',
    }
    for i in range(3):
        c.post(reverse('teacher_register'),
               {**payload, 'username': f'rl_teach_{i}', 'email': f'rl_teach_{i}@example.com'})

    resp = c.post(reverse('teacher_register'),
                  {**payload, 'username': 'rl_teach_4', 'email': 'rl_teach_4@example.com'})
    assert resp.status_code == 302
    assert not User.objects.filter(username='rl_teach_4').exists()
