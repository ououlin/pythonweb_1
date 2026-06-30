import csv
import json
import re
from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import StreamingHttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.classroom import services as classroom_services
from apps.classroom.roles import get_teacher, teacher_required
from learning.services import get_or_create_student

from . import services


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _resolve_classroom_or_redirect(request, classroom_id):
    teacher = get_teacher(request.user)
    classroom = classroom_services.get_classroom_for_teacher(teacher, classroom_id)
    if not classroom:
        messages.error(request, '班级不存在或无权访问。')
        return None, redirect('teacher_workspace')
    return classroom, None


def _resolve_range(request):
    key = services.normalize_range(request.GET.get('range', services.DEFAULT_RANGE))
    return key, services.resolve_since(key)


def _safe_filename(name: str) -> str:
    """Strip characters that confuse the Content-Disposition header."""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', '_', name).strip()
    return cleaned or 'classroom'


class _CSVBuffer:
    """File-like buffer for ``csv.writer`` whose write() returns the value."""
    def write(self, value):
        return value


def _stream_csv(rows, filename: str) -> StreamingHttpResponse:
    """Stream rows out as a CSV with UTF-8 BOM (Excel-friendly)."""
    buffer = _CSVBuffer()
    writer = csv.writer(buffer)

    def _generator():
        yield '﻿'  # UTF-8 BOM so Excel reads Chinese correctly
        for row in rows:
            yield writer.writerow(row)

    response = StreamingHttpResponse(_generator(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


# ---------------------------------------------------------------------------
# Dashboards
# ---------------------------------------------------------------------------

@teacher_required
def classroom_dashboard(request, classroom_id):
    classroom, redirect_response = _resolve_classroom_or_redirect(request, classroom_id)
    if redirect_response:
        return redirect_response

    range_key, since = _resolve_range(request)

    kpis = services.classroom_kpis(classroom, since=since)
    heatmap = services.classroom_heatmap(classroom, since=since)
    hard_lessons = services.classroom_hard_lessons(classroom, since=since)
    assignment_completion = services.classroom_assignment_completion(classroom, since=since)

    chart_data = {
        'assignment_labels': [a['title'] for a in assignment_completion],
        'assignment_pct': [a['completion_pct'] for a in assignment_completion],
        'hard_lesson_labels': [hl['title'] for hl in hard_lessons],
        'hard_lesson_wrong_pct': [hl['wrong_rate_pct'] for hl in hard_lessons],
    }
    range_options = [
        {'key': key, 'label': services.RANGE_LABELS[key]}
        for key, _ in services.RANGE_CHOICES
    ]
    return render(request, 'analytics/classroom_dashboard.html', {
        'classroom': classroom,
        'kpis': kpis,
        'heatmap': heatmap,
        'hard_lessons': hard_lessons,
        'assignment_completion': assignment_completion,
        'chart_data_json': json.dumps(chart_data, ensure_ascii=False),
        'range_key': range_key,
        'range_label': services.RANGE_LABELS[range_key],
        'range_options': range_options,
        'since': since,
    })


@login_required
def student_dashboard(request):
    student = get_or_create_student(request.user)
    range_key, since = _resolve_range(request)
    timeline_days = services.timeline_days_for_range(range_key)

    overview = services.student_overview(student, since=since)
    radar = services.student_path_radar(student, since=since)
    sw = services.student_strengths_and_weaknesses(student, since=since)
    timeline = services.student_activity_timeline(student, days=timeline_days)

    chart_data = {
        'radar_labels': [r['path'] for r in radar],
        'radar_values': [r['completion_pct'] for r in radar],
        'timeline_labels': [t['label'] for t in timeline],
        'timeline_values': [t['count'] for t in timeline],
    }
    range_options = [
        {'key': key, 'label': services.RANGE_LABELS[key]}
        for key, _ in services.RANGE_CHOICES
    ]
    return render(request, 'analytics/student_dashboard.html', {
        'student': student,
        'overview': overview,
        'radar': radar,
        'strong': sw['strong'],
        'weak': sw['weak'],
        'timeline': timeline,
        'timeline_days': timeline_days,
        'chart_data_json': json.dumps(chart_data, ensure_ascii=False),
        'range_key': range_key,
        'range_label': services.RANGE_LABELS[range_key],
        'range_options': range_options,
        'since': since,
    })


# ---------------------------------------------------------------------------
# CSV exports
# ---------------------------------------------------------------------------

def _csv_filename(classroom, slug: str, range_key: str) -> str:
    stem = _safe_filename(classroom.name)
    today = timezone.localdate().strftime('%Y%m%d')
    return f'{stem}_{slug}_{range_key}_{today}.csv'


@teacher_required
def export_students_csv(request, classroom_id):
    classroom, redirect_response = _resolve_classroom_or_redirect(request, classroom_id)
    if redirect_response:
        return redirect_response

    range_key, since = _resolve_range(request)
    rows = services.classroom_student_rows(classroom, since=since)

    def _iter():
        yield ['学生昵称', '用户名', '加入日期', '已完成', '总作业项', '完成率(%)', '均分']
        for row in rows:
            student = row['student']
            yield [
                student.nickname,
                student.user.username,
                _fmt_dt(row['joined_at']),
                row['done'],
                row['total'],
                row['completion_pct'],
                row['avg_score'],
            ]

    return _stream_csv(_iter(), _csv_filename(classroom, 'students', range_key))


@teacher_required
def export_heatmap_csv(request, classroom_id):
    classroom, redirect_response = _resolve_classroom_or_redirect(request, classroom_id)
    if redirect_response:
        return redirect_response

    range_key, since = _resolve_range(request)
    heatmap = services.classroom_heatmap(classroom, since=since)

    def _iter():
        header = ['学生'] + [f'{l["path"]} / {l["title"]}' for l in heatmap['lessons']]
        yield header
        for row in heatmap['rows']:
            yield [row['student'].nickname] + [
                _status_label(cell['status']) for cell in row['cells']
            ]

    return _stream_csv(_iter(), _csv_filename(classroom, 'heatmap', range_key))


@teacher_required
def export_hard_lessons_csv(request, classroom_id):
    classroom, redirect_response = _resolve_classroom_or_redirect(request, classroom_id)
    if redirect_response:
        return redirect_response

    range_key, since = _resolve_range(request)
    hard = services.classroom_hard_lessons(classroom, limit=50, since=since)

    def _iter():
        yield ['关卡', '所属模块', '尝试次数', '错答数', '错答率(%)', '均分']
        for hl in hard:
            yield [
                hl['title'], hl['module'],
                hl['attempts'], hl['wrong'],
                hl['wrong_rate_pct'], hl['avg_score'],
            ]

    return _stream_csv(_iter(), _csv_filename(classroom, 'hard_lessons', range_key))


# ---------------------------------------------------------------------------
# Tiny formatters
# ---------------------------------------------------------------------------

def _fmt_dt(value) -> str:
    if value is None:
        return ''
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime('%Y-%m-%d %H:%M')
    return value.strftime('%Y-%m-%d')


_STATUS_LABELS = {
    'pending': '未完成',
    'completed': '已完成',
    'late': '逾期完成',
    'missing': '未指派',
}


def _status_label(status: str) -> str:
    return _STATUS_LABELS.get(status, status)
