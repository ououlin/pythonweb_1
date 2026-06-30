from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views
from .ratelimit import limit as ratelimit, post_field


# Wrap Django's built-in CBVs with our friendly ratelimit decorator.
# Each is fronted with both an IP rule (anti-distributed) and a per-account
# rule (anti-single-target brute-force), where applicable.

_password_change_view = ratelimit(
    rules=[{'key': 'user', 'rate': '5/m'}],
    redirect_to='password_change',
)(auth_views.PasswordChangeView.as_view(
    template_name='accounts/password_change_form.html',
    success_url=reverse_lazy('password_change_done'),
))

_password_reset_view = ratelimit(
    rules=[
        {'key': 'ip', 'rate': '5/m'},
        {'key': post_field('email'), 'rate': '3/h'},
    ],
    redirect_to='password_reset',
)(auth_views.PasswordResetView.as_view(
    template_name='registration/password_reset_form.html',
    email_template_name='registration/password_reset_email.txt',
    html_email_template_name='registration/password_reset_email.html',
    subject_template_name='registration/password_reset_subject.txt',
    extra_email_context={'site_name': 'Liou'},
    success_url=reverse_lazy('password_reset_done'),
))


urlpatterns = [
    # Email verification — order matters: `resend` must beat `<str:token>`.
    path('verify-email/resend/', views.resend_verification, name='resend_verification'),
    path('verify-email/<str:token>/', views.verify_email, name='verify_email'),

    # Email change — same gotcha: `confirm/<token>` must come *after* explicit paths.
    path('email-change/', views.request_email_change, name='request_email_change'),
    path('email-change/confirm/<str:token>/', views.confirm_email_change, name='confirm_email_change'),

    # Password change — ratelimited per-user.
    path('password-change/', _password_change_view, name='password_change'),
    path('password-change/done/',
         auth_views.PasswordChangeDoneView.as_view(
             template_name='accounts/password_change_done.html',
         ),
         name='password_change_done'),

    # Password reset — ratelimited per-IP + per-email.
    path('password-reset/', _password_reset_view, name='password_reset'),
    path('password-reset/done/',
         auth_views.PasswordResetDoneView.as_view(
             template_name='registration/password_reset_done.html',
         ),
         name='password_reset_done'),
    path('password-reset/confirm/<uidb64>/<token>/',
         auth_views.PasswordResetConfirmView.as_view(
             template_name='registration/password_reset_confirm.html',
             success_url=reverse_lazy('password_reset_complete'),
         ),
         name='password_reset_confirm'),
    path('password-reset/complete/',
         auth_views.PasswordResetCompleteView.as_view(
             template_name='registration/password_reset_complete.html',
         ),
         name='password_reset_complete'),
]
