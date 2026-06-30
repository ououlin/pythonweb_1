"""Account-lifecycle models.

Kept intentionally minimal: token state lives in signed values
(``django.core.signing``), not the DB. This model only tracks *terminal*
state (verified yes/no, last-sent timestamp for cooldown).
"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class EmailVerification(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='email_verification',
        verbose_name='用户',
    )
    verified_at = models.DateTimeField(null=True, blank=True, verbose_name='验证时间')
    last_sent_at = models.DateTimeField(null=True, blank=True, verbose_name='上次发送时间')
    send_count = models.PositiveIntegerField(default=0, verbose_name='发送次数')

    class Meta:
        verbose_name = '邮箱验证'
        verbose_name_plural = '邮箱验证'
        indexes = [
            models.Index(fields=['verified_at']),
        ]

    def __str__(self) -> str:
        state = '已验证' if self.is_verified else '未验证'
        return f'{self.user.username} ({state})'

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None

    def mark_verified(self) -> None:
        if self.verified_at is None:
            self.verified_at = timezone.now()
            self.save(update_fields=['verified_at'])

    def reset_to_verified(self) -> None:
        """Force the verification state to the current timestamp.

        Used by email-change flow where ownership of the new mailbox was
        just proven via signed token, so re-verifying is redundant.
        """
        self.verified_at = timezone.now()
        self.save(update_fields=['verified_at'])

    def mark_sent(self) -> None:
        self.last_sent_at = timezone.now()
        self.send_count = (self.send_count or 0) + 1
        self.save(update_fields=['last_sent_at', 'send_count'])
