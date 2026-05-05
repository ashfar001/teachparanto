"""
ai_module.py — Rule-Based AI Insights for Aldra
=================================================
Generates smart analytics from existing school data without external APIs.
Produces actionable insights: at-risk students, attendance trends,
top/bottom performers, subject difficulty, workload balance.
"""

from datetime import date, timedelta
from collections import defaultdict

from .models import Student, Teacher, Class, Attendance, Mark, Assignment


def _pct(part, total):
    return round(part / total * 100, 1) if total else 0


def get_attendance_insights():
    """Return attendance analytics: overall rate, class breakdown, at-risk students."""
    today = date.today()
    thirty_days_ago = today - timedelta(days=30)

    qs = Attendance.objects.filter(date__gte=thirty_days_ago)
    total = qs.count()
    present = qs.filter(status__in=['present', 'late']).count()
    overall_pct = _pct(present, total)

    # Per-class breakdown
    class_stats = []
    for cls in Class.objects.all().select_related():
        cls_att = qs.filter(student__student_class=cls)
        t = cls_att.count()
        p = cls_att.filter(status__in=['present', 'late']).count()
        class_stats.append({
            'class': cls.name,
            'total': t,
            'present': p,
            'pct': _pct(p, t),
        })
    class_stats.sort(key=lambda x: x['pct'])

    # At-risk students (attendance < 75% in last 30 days)
    at_risk = []
    for student in Student.objects.filter(status='active').select_related('student_class'):
        s_att = qs.filter(student=student)
        t = s_att.count()
        if t < 5:
            continue
        p = s_att.filter(status__in=['present', 'late']).count()
        pct = _pct(p, t)
        if pct < 75:
            at_risk.append({
                'name': student.name,
                'class': student.student_class.name if student.student_class else '—',
                'pct': pct,
                'absent_days': t - p,
            })
    at_risk.sort(key=lambda x: x['pct'])

    return {
        'overall_pct': overall_pct,
        'total_records': total,
        'class_stats': class_stats,
        'at_risk': at_risk[:10],
        'at_risk_count': len(at_risk),
    }


def get_academic_insights():
    """Return marks analytics: subject averages, top/bottom performers, grade distribution."""
    marks = Mark.objects.select_related('student', 'subject')

    if not marks.exists():
        return {'no_data': True}

    # Subject-wise average
    subject_totals = defaultdict(lambda: {'sum': 0, 'count': 0, 'below_50': 0})
    for m in marks:
        s_name = m.subject.name if m.subject else 'Unknown'
        if m.total_marks:
            pct = m.marks_obtained / m.total_marks * 100
            subject_totals[s_name]['sum'] += pct
            subject_totals[s_name]['count'] += 1
            if pct < 50:
                subject_totals[s_name]['below_50'] += 1

    subject_avgs = []
    for name, data in subject_totals.items():
        avg = _pct(data['sum'], data['count']) if data['count'] else 0
        fail_rate = _pct(data['below_50'], data['count'])
        subject_avgs.append({
            'subject': name,
            'avg': avg,
            'count': data['count'],
            'fail_rate': fail_rate,
        })
    subject_avgs.sort(key=lambda x: x['avg'])

    # Student overall averages
    student_marks = defaultdict(lambda: {'sum': 0, 'count': 0, 'name': '', 'class': ''})
    for m in marks:
        if m.total_marks:
            sid = m.student_id
            student_marks[sid]['sum'] += m.marks_obtained / m.total_marks * 100
            student_marks[sid]['count'] += 1
            student_marks[sid]['name'] = m.student.name if m.student else str(sid)
            student_marks[sid]['class'] = m.student.student_class.name if (m.student and m.student.student_class) else '—'

    student_avgs = []
    for sid, data in student_marks.items():
        if data['count']:
            student_avgs.append({
                'name': data['name'],
                'class': data['class'],
                'avg': round(data['sum'] / data['count'], 1),
            })
    student_avgs.sort(key=lambda x: x['avg'], reverse=True)

    # Grade distribution
    grade_dist = defaultdict(int)
    for m in marks:
        grade_dist[m.grade or 'N/A'] += 1

    return {
        'subject_avgs': subject_avgs,
        'top_students': student_avgs[:5],
        'bottom_students': student_avgs[-5:][::-1],
        'hardest_subjects': [s for s in subject_avgs if s['avg'] < 60][:5],
        'grade_distribution': dict(grade_dist),
        'total_marks': marks.count(),
    }


def get_workload_insights():
    """Teacher workload: classes taught and subjects assigned."""
    teachers = Teacher.objects.all()
    workload = []
    for t in teachers:
        classes = Class.objects.filter(class_teacher=t).count()
        subjects_count = t.subjects.count() if hasattr(t, 'subjects') else 0
        workload.append({
            'name': t.name,
            'assignments': '—',
            'classes': classes,
            'subjects': subjects_count,
            'score': classes * 2 + subjects_count,
        })
    workload.sort(key=lambda x: x['score'], reverse=True)
    return {'teachers': workload}


def get_assignment_insights():
    """Assignment completion and overdue stats."""
    today = date.today()
    total = Assignment.objects.count()
    overdue = Assignment.objects.filter(due_date__lt=today).count()
    upcoming = Assignment.objects.filter(due_date__gte=today).count()

    return {
        'total': total,
        'overdue': overdue,
        'upcoming': upcoming,
        'overdue_pct': _pct(overdue, total),
    }


def generate_all_insights():
    """Aggregate all insights for the dashboard."""
    attendance = get_attendance_insights()
    academic = get_academic_insights()
    workload = get_workload_insights()
    assignments = get_assignment_insights()

    # Build summary cards
    alerts = []
    if attendance.get('at_risk_count', 0) > 0:
        alerts.append({
            'severity': 'warning',
            'title': f"{attendance['at_risk_count']} students below 75% attendance",
            'detail': 'These students may be at risk of being barred from exams.',
        })
    if attendance.get('overall_pct', 100) < 80:
        alerts.append({
            'severity': 'critical',
            'title': f"School-wide attendance is {attendance.get('overall_pct')}%",
            'detail': 'Overall attendance has dropped significantly in the last 30 days.',
        })
    if assignments.get('overdue', 0) > 0:
        alerts.append({
            'severity': 'info',
            'title': f"{assignments['overdue']} assignments are past due date",
            'detail': 'Consider closing or extending these assignments.',
        })
    if not academic.get('no_data') and academic.get('hardest_subjects'):
        subjects = ', '.join(s['subject'] for s in academic['hardest_subjects'])
        alerts.append({
            'severity': 'info',
            'title': f'Low average in: {subjects}',
            'detail': 'Students are struggling in these subjects. Consider remedial sessions.',
        })

    return {
        'attendance': attendance,
        'academic': academic,
        'workload': workload,
        'assignments': assignments,
        'alerts': alerts,
    }
