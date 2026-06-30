from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import DungeonItem, Lesson, StudentProfile


class StudentRegisterForm(UserCreationForm):
    username = forms.CharField(
        max_length=150,
        label='用户名',
        help_text='可使用中文、字母、数字，长度不超过 150 个字符。',
    )
    email = forms.EmailField(
        max_length=254, required=True, label='邮箱',
        help_text='用于密码找回和重要通知。',
    )
    nickname = forms.CharField(max_length=50, label='昵称')
    school = forms.CharField(max_length=100, required=False, label='学校')
    major = forms.CharField(max_length=100, required=False, label='专业')

    class Meta:
        model = User
        fields = ('username', 'email', 'nickname', 'school', 'major', 'password1', 'password2')
        labels = {'username': '用户名'}

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('这个用户名已经被注册了，请换一个。')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('该邮箱已注册，请直接登录或找回密码。')
        return email

    def clean_nickname(self):
        nickname = self.cleaned_data['nickname'].strip()
        if len(nickname) < 2:
            raise forms.ValidationError('昵称至少 2 个字符。')
        return nickname

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            StudentProfile.objects.update_or_create(
                user=user,
                defaults={
                    'nickname': self.cleaned_data['nickname'],
                    'school': self.cleaned_data.get('school', ''),
                    'major': self.cleaned_data.get('major', ''),
                },
            )
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ('nickname', 'school', 'major', 'bio')


class LessonCompletionForm(forms.Form):
    answer = forms.CharField(required=False, max_length=255)

    def clean_answer(self):
        return self.cleaned_data['answer'].strip()


class DungeonSkillForm(forms.Form):
    skill = forms.IntegerField(required=False, label='技能 ID')
    answer = forms.CharField(required=False, max_length=255)

    def clean_answer(self):
        return (self.cleaned_data.get('answer') or '').strip()


class DungeonItemUseForm(forms.Form):
    item_id = forms.IntegerField()
    quantity = forms.IntegerField(min_value=1, max_value=99, initial=1)


class DungeonBossForm(forms.Form):
    action = forms.ChoiceField(choices=[('attack', '攻击'), ('skill', '技能'), ('open_chest', '开启宝箱')], label='行动')
    answer = forms.CharField(required=False, max_length=255, label='答案')
    item_id = forms.IntegerField(required=False, label='道具')

    def clean_answer(self):
        return self.cleaned_data['answer'].strip()
