from django.urls import path

from . import views

urlpatterns = [
    # Teacher onboarding
    path('teacher/register/', views.teacher_register, name='teacher_register'),

    # Teacher workspace
    path('teacher/', views.teacher_workspace, name='teacher_workspace'),
    path('teacher/classrooms/new/', views.classroom_create, name='classroom_create'),
    path('teacher/classrooms/<int:classroom_id>/', views.classroom_detail, name='classroom_detail'),
    path('teacher/classrooms/<int:classroom_id>/regenerate-code/',
         views.classroom_regenerate_code, name='classroom_regenerate_code'),
    path('teacher/classrooms/<int:classroom_id>/assignments/new/',
         views.assignment_create, name='assignment_create'),
    path('teacher/assignments/<int:assignment_id>/',
         views.assignment_detail_teacher, name='assignment_detail_teacher'),
    path('teacher/submissions/<int:submission_id>/grade/',
         views.grade_submission, name='grade_submission'),

    # Student side
    path('classrooms/', views.student_classrooms, name='student_classrooms'),
    path('classrooms/join/', views.student_join_classroom, name='student_join_classroom'),
    path('assignments/', views.student_assignments, name='student_assignments'),
    path('assignments/<int:assignment_id>/', views.student_assignment_detail,
         name='student_assignment_detail'),
]
