"""Send a test email to verify SMTP wiring.

Usage:
    python manage.py send_test_email --to ops@example.com
    python manage.py send_test_email --to ops@example.com --html

Fails loudly: connection errors / auth failures surface as the command's
exit code, so you can wire this into a deploy smoke-test step.
"""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = '发送测试邮件，用于验证 SMTP / DEFAULT_FROM_EMAIL 配置。'

    def add_arguments(self, parser):
        parser.add_argument('--to', required=True, help='收件人邮箱（必填）')
        parser.add_argument('--subject', default='[Liou] SMTP 自检', help='邮件标题')
        parser.add_argument('--html', action='store_true', help='附带一份 HTML 版本')

    def handle(self, *args, **options):
        to = options['to']
        subject = options['subject']
        text_body = (
            f"这是来自 {getattr(settings, 'SITE_NAME', 'Liou')} 的 SMTP 自检邮件。\n"
            f"如果你收到了这封邮件，说明 {settings.EMAIL_BACKEND} 已经联通。\n"
            f"SITE_URL = {settings.SITE_URL}\n"
            f"DEFAULT_FROM_EMAIL = {settings.DEFAULT_FROM_EMAIL}\n"
        )
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[to],
        )
        if options['html']:
            msg.attach_alternative(
                f'<p>{text_body.replace(chr(10), "<br>")}</p>',
                'text/html',
            )
        try:
            sent = msg.send(fail_silently=False)
        except Exception as exc:  # noqa: BLE001 — surface any SMTP error
            raise CommandError(f'发送失败：{exc.__class__.__name__}: {exc}') from exc

        if sent:
            self.stdout.write(self.style.SUCCESS(f'已发送 1 封测试邮件到 {to}'))
        else:
            raise CommandError('send() 返回 0，邮件未发出，请检查 EMAIL_BACKEND 配置。')
