from django import forms


class EmailChangeForm(forms.Form):
    new_email = forms.EmailField(
        max_length=254, label='新邮箱',
        widget=forms.EmailInput(attrs={'placeholder': '请输入新邮箱'}),
    )
    current_password = forms.CharField(
        label='当前密码',
        widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}),
        help_text='为了安全，请再次确认你当前的密码。',
    )

    def clean_new_email(self):
        return self.cleaned_data['new_email'].strip().lower()
