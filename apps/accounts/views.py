from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import services
from .forms import EmailChangeForm
from .ratelimit import limit as ratelimit, post_field


def verify_email(request, token: str):
    """GET endpoint hit from the email link. Marks email verified or shows error."""
    try:
        user = services.verify_email_with_token(token)
    except services.VerificationError as exc:
        return render(request, 'accounts/verify_result.html', {
            'success': False,
            'error': str(exc),
        })
    return render(request, 'accounts/verify_result.html', {
        'success': True,
        'verified_user': user,
    })


@login_required
@require_POST
def resend_verification_post(request):
    return _resend(request)


@login_required
@ratelimit(rules=[{'key': 'ip', 'rate': '6/h'}], redirect_to='dashboard')
def resend_verification(request):
    if request.method == 'POST':
        return _resend(request)
    # GET fallback so the link in the verify_result page works for refresh.
    return _resend(request)


def _resend(request):
    try:
        result = services.send_verification_email(request.user)
    except services.CooldownError as exc:
        messages.warning(request, f'操作太频繁，请 {exc.retry_after} 秒后再试。')
        return redirect(_post_resend_redirect(request.user))

    if result.sent:
        messages.success(request, '验证邮件已发送，请查收。')
    elif result.skipped_reason == 'already_verified':
        messages.info(request, '邮箱已验证，无需重复操作。')
    elif result.skipped_reason == 'no_email':
        messages.error(request, '账号未绑定邮箱，请联系管理员。')
    return redirect(_post_resend_redirect(request.user))


def _post_resend_redirect(user):
    if hasattr(user, 'teacher_profile'):
        return 'teacher_workspace'
    return 'dashboard'


# ---------------------------------------------------------------------------
# Email change
# ---------------------------------------------------------------------------

@login_required
@ratelimit(rules=[{'key': 'user', 'rate': '5/h'}], redirect_to='profile')
def request_email_change(request):
    """Profile-side endpoint: collect new email + password, fire confirm mail."""
    if request.method == 'POST':
        form = EmailChangeForm(request.POST)
        if form.is_valid():
            try:
                new_email = services.request_email_change(
                    request.user,
                    new_email=form.cleaned_data['new_email'],
                    current_password=form.cleaned_data['current_password'],
                )
            except services.EmailChangeError as exc:
                messages.error(request, str(exc))
                return render(request, 'accounts/email_change_form.html', {'form': form})
            messages.success(
                request,
                f'已向 {new_email} 发送确认邮件，点击邮件中的链接后换绑生效。',
            )
            return redirect('profile')
    else:
        form = EmailChangeForm()
    return render(request, 'accounts/email_change_form.html', {'form': form})


def confirm_email_change(request, token: str):
    """Apply the change after the user clicks the link in the new mailbox."""
    try:
        user, old_email, new_email = services.confirm_email_change(token)
    except services.EmailChangeError as exc:
        return render(request, 'accounts/email_change_result.html', {
            'success': False, 'error': str(exc),
        })
    return render(request, 'accounts/email_change_result.html', {
        'success': True,
        'changed_user': user,
        'old_email': old_email,
        'new_email': new_email,
    })
