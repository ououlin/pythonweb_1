from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from learning.models import Lesson

from .models import Assignment, AssignmentSubmission, Classroom, TeacherProfile


class TeacherRegisterForm(UserCreationForm):
    email = forms.EmailField(
        max_length=254, required=True, label='邮箱',
        help_text='用于接收班级通知、密码找回。',
    )
    display_name = forms.CharField(max_length=80, label='教师姓名')
    school = forms.CharField(max_length=120, required=False, label='所属学校')
    department = forms.CharField(max_length=120, required=False, label='院系')

    class Meta:
        model = User
        fields = ('username', 'email', 'display_name', 'school', 'department', 'password1', 'password2')

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('该用户名已被注册。')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('该邮箱已注册，请直接登录或找回密码。')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            TeacherProfile.objects.update_or_create(
                user=user,
                defaults={
                    'display_name': self.cleaned_data['display_name'].strip(),
                    'school': self.cleaned_data.get('school', '').strip(),
                    'department': self.cleaned_data.get('department', '').strip(),
                },
            )
        return user


class TeacherProfileForm(forms.ModelForm):
    class Meta:
        model = TeacherProfile
        fields = ('display_name', 'school', 'department', 'bio')
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 4}),
        }
        labels = {
            'display_name': '教师姓名',
            'school': '所属学校',
            'department': '院系',
            'bio': '教师简介',
        }


class ClassroomForm(forms.ModelForm):
    class Meta:
        model = Classroom
        fields = ('name', 'description')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }


class JoinClassroomForm(forms.Form):
    invite_code = forms.CharField(
        max_length=16, label='班级邀请码',
        widget=forms.TextInput(attrs={'placeholder': '请输入 8 位邀请码', 'autocapitalize': 'characters'}),
    )


class GradeSubmissionForm(forms.Form):
    """Teacher-side grading: comment + optional score / status override."""
    teacher_comment = forms.CharField(
        required=False, label='教师评语',
        widget=forms.Textarea(attrs={'rows': 5, 'placeholder': '例如：思路清晰，可以再优化…'}),
    )
    score = forms.IntegerField(
        required=False, min_value=0, max_value=100, label='得分覆盖',
        help_text='留空保持自动批改结果；填入则强制为该值。',
    )
    status = forms.ChoiceField(
        required=False, label='状态覆盖',
        choices=[('', '保持现状')] + list(AssignmentSubmission.STATUS_CHOICES),
    )


class AssignmentForm(forms.ModelForm):
    lesson_ids = forms.ModelMultipleChoiceField(
        queryset=Lesson.objects.select_related('module', 'module__course_path').order_by(
            'module__course_path__order', 'module__order', 'order',
        ),
        widget=forms.CheckboxSelectMultiple,
        label='选择关卡',
    )

    class Meta:
        model = Assignment
        fields = ('title', 'description', 'due_at', 'is_published')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'due_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }
        labels = {
            'title': '作业标题',
            'description': '作业说明',
            'due_at': '截止时间',
            'is_published': '立即发布',
        }
