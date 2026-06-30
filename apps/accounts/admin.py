from django.contrib import admin

from .models import EmailVerification


@admin.register(EmailVerification)
class EmailVerificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'verified_at', 'last_sent_at', 'send_count')
    list_filter = ('verified_at',)
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('last_sent_at', 'send_count')
