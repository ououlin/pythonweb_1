from django.urls import path

from . import views

urlpatterns = [
    path('teacher/classrooms/<int:classroom_id>/analytics/',
         views.classroom_dashboard, name='classroom_analytics'),
    path('teacher/classrooms/<int:classroom_id>/analytics/export/students.csv',
         views.export_students_csv, name='classroom_export_students_csv'),
    path('teacher/classrooms/<int:classroom_id>/analytics/export/heatmap.csv',
         views.export_heatmap_csv, name='classroom_export_heatmap_csv'),
    path('teacher/classrooms/<int:classroom_id>/analytics/export/hard-lessons.csv',
         views.export_hard_lessons_csv, name='classroom_export_hard_lessons_csv'),
    path('me/analytics/', views.student_dashboard, name='student_analytics'),
]
