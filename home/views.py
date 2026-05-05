from django.shortcuts import render, get_object_or_404, redirect
from .models import (
    Student, Class, Subject, Attendance, Teacher, Assignment,
    Announcement, Profile, Mark, Period, TimetableEntry, Notification,
    GroupMessage, DailyLog, Material, HealthRecord, LeaveRequest,
    CallbackTicket, ExamApplication, StudentLeaveRequest,
)
from datetime import date, timedelta, datetime
from django.utils import timezone
import csv
import io
import json
import calendar as cal_mod
import random
from django.http import HttpResponse, JsonResponse
from django.conf import settings
from django.contrib import messages
from .forms import StudentForm, TeacherForm, ClassForm, BulkMarkForm
from .forms import AssignmentForm, AnnouncementForm, RegistrationForm
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.hashers import make_password
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Table, TableStyle
from django.views.decorators.csrf import csrf_exempt
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg, Count, Q, F
from django.db.models.fields import FloatField
from . import notifications as notif_helpers
from .security import require_role, validate_phone, validate_name


@csrf_exempt
def rfid_data(request):
    if request.method == 'POST':
        data = json.loads(request.body.decode('utf-8'))
        card_uid = data.get('card_uid')
        token = data.get('device_token')

        print(f"RFID Received: {card_uid} from {token}")

        # You can add database save logic here
        return JsonResponse({'status': 'success', 'card': card_uid})

    return JsonResponse({'error': 'Invalid request'}, status=400)


@require_role('admin', 'teacher')
def attendance_dashboard(request):
    classes = Class.objects.all()
    subjects = Subject.objects.all()
    students = Student.objects.all()

    # Filters
    selected_class = request.GET.get('class')
    selected_subject = request.GET.get('subject')
    selected_date = request.GET.get('date', date.today())

    # If this is a POST, we're recording attendance for a specific class/date
    if request.method == 'POST':
        # require class and date
        post_class = request.POST.get('class')
        post_date = request.POST.get('date', '')
        if not post_class:
            messages.error(request, 'Please select a class to record attendance.')
            return redirect('attendance')

        # permission: staff or class teacher
        class_obj = get_object_or_404(Class, id=post_class)
        allowed = False
        if request.user.is_authenticated:
            if request.user.is_staff:
                allowed = True
            elif class_obj.class_teacher and getattr(request.user, 'email', None) and getattr(class_obj.class_teacher, 'email', None):
                try:
                    allowed = request.user.email.lower() == class_obj.class_teacher.email.lower()
                except Exception:
                    allowed = False

        if not allowed:
            messages.error(request, 'You do not have permission to record attendance for this class.')
            return redirect('attendance')

        # parse date
        try:
            att_date = date.fromisoformat(post_date) if isinstance(post_date, str) and post_date else date.today()
        except Exception:
            att_date = date.today()

        # get students in class
        stud_qs = Student.objects.filter(student_class=class_obj, status='active')
        recorded_by = Teacher.objects.filter(email=request.user.email).first()

        for s in stud_qs:
            status_val = request.POST.get(f'status_{s.id}', '')
            reason = request.POST.get(f'reason_{s.id}', '')
            if not status_val:
                # skip if no value provided
                continue
            Attendance.objects.update_or_create(
                student=s,
                date=att_date,
                defaults={
                    'status': status_val,
                    'reason': reason or None,
                    'recorded_by': recorded_by,
                }
            )
            # Auto-notify parent if student is absent
            if status_val == 'absent':
                notif_helpers.notify_student_absent(
                    s.name,
                    class_obj.name,
                    school_id=request.session.get('school_id', ''),
                )

        messages.success(request, f'Attendance recorded for {class_obj.name} on {att_date}.')
        return redirect(f"{request.path}?class={post_class}&date={att_date}")

    if selected_class:
        students = students.filter(student_class__id=selected_class)

    # Attendance Summary
    total_students = students.count()
    present = Attendance.objects.filter(status='present', date=selected_date).count()
    late = Attendance.objects.filter(status='late', date=selected_date).count()
    absent = Attendance.objects.filter(status='absent', date=selected_date).count()
    excused = Attendance.objects.filter(status='excused', date=selected_date).count()

    attendance_rate = (present / total_students * 100) if total_students else 0

    context = {
        'classes': classes,
        'subjects': subjects,
        'students': students,
        'selected_class': selected_class,
        'selected_date': selected_date,
        'present': present,
        'late': late,
        'absent': absent,
        'excused': excused,
        'attendance_rate': round(attendance_rate, 1),
    }

    return render(request, 'attendance.html', context)

def homefn(request):
    # Role-based redirects
    user_role = request.session.get('user_role', '')
    if user_role == 'student':
        return redirect('parent_dashboard')
    if user_role == 'teacher':
        return redirect('teacher_dashboard')

    # ── Core counts ───────────────────────────────────────────────
    total_students = Student.objects.filter(status='active').count()
    total_teachers = Teacher.objects.count()
    total_classes  = Class.objects.count()
    current_year   = timezone.now().year
    academic_year  = f"{current_year}-{current_year+1}"

    # ── Today's attendance ────────────────────────────────────────
    today = timezone.now().date()
    today_att       = Attendance.objects.filter(date=today)
    att_present     = today_att.filter(status='present').count()
    att_absent      = today_att.filter(status='absent').count()
    att_late        = today_att.filter(status='late').count()
    att_excused     = today_att.filter(status='excused').count()
    att_total       = today_att.count() or 1
    att_present_pct = round(att_present / att_total * 100)
    att_absent_pct  = round(att_absent  / att_total * 100)
    att_late_pct    = round(att_late    / att_total * 100)

    # ── Monthly attendance chart (last 8 months) ─────────────────
    monthly_labels  = []
    monthly_present = []
    monthly_absent  = []
    for i in range(7, -1, -1):
        month = (today.month - 1 - i) % 12 + 1
        year  = today.year + ((today.month - 1 - i) // 12)
        monthly_labels.append(cal_mod.month_abbr[month])
        m_att   = Attendance.objects.filter(date__year=year, date__month=month)
        m_total = m_att.count() or 1
        monthly_present.append(round(m_att.filter(status='present').count() / m_total * 100))
        monthly_absent.append(round(m_att.filter(status='absent').count()  / m_total * 100))

    # ── Recent students ──────────────────────────────────────────
    recent_students = Student.objects.select_related('student_class').order_by('-id')[:6]

    # ── Recent announcements ─────────────────────────────────────
    try:
        recent_announcements = list(Announcement.objects.order_by('-created_at')[:4])
    except Exception:
        recent_announcements = list(Announcement.objects.order_by('-id')[:4])

    # ── Fee metrics (placeholder until fee module is built) ──────
    fee_collected_pct = 78
    pending_fees_count = int(total_students * 0.22) if total_students else 0

    # ── REAL Smart Alerts (from actual DB data) ──────────────────
    smart_alerts = []

    # Alert: Students absent today
    if att_absent > 0:
        absent_pct = round(att_absent / (total_students or 1) * 100)
        alert_type = 'critical' if absent_pct > 15 else 'warning'
        smart_alerts.append({
            'type': alert_type,
            'text': f'{att_absent} students absent today ({absent_pct}% of total)',
            'action': 'View List',
        })

    # Alert: Classes with no attendance marked today
    classes_with_att = today_att.values('student__student_class').distinct().count()
    unmarked = total_classes - classes_with_att
    if unmarked > 0:
        smart_alerts.append({
            'type': 'warning',
            'text': f'{unmarked} class(es) have not marked attendance today',
            'action': 'Remind Staff',
        })

    # Alert: Students with low attendance (< 75% over 30 days)
    start_30d = today - timedelta(days=30)
    low_att_students = []
    for s in Student.objects.filter(status='active'):
        att_qs = Attendance.objects.filter(student=s, date__gte=start_30d)
        total = att_qs.count()
        if total >= 5:  # Only alert if enough data
            present = att_qs.filter(status='present').count()
            pct = round(present / total * 100)
            if pct < 75:
                low_att_students.append({'name': s.name, 'pct': pct})
    if low_att_students:
        smart_alerts.append({
            'type': 'critical',
            'text': f'{len(low_att_students)} student(s) below 75% attendance (30 days)',
            'action': 'View List',
        })

    # Alert: Live period info
    now_time = datetime.now().time()
    active_period = Period.objects.filter(
        start_time__lte=now_time, end_time__gte=now_time, is_break=False
    ).first()
    if active_period:
        today_day = today.weekday()  # 0=Mon
        active_classes = TimetableEntry.objects.filter(
            day=today_day, period=active_period
        ).count()
        smart_alerts.append({
            'type': 'info',
            'text': f'Period {active_period.number} running ({active_period.start_time.strftime("%H:%M")}–{active_period.end_time.strftime("%H:%M")}) — {active_classes} classes active',
            'action': 'View Timetable',
        })

    # ── REAL Academic Performance (from actual marks) ────────────
    subject_stats = (
        Mark.objects.values('subject__name')
        .annotate(
            avg_pct=Avg(F('marks_obtained') * 100.0 / F('total_marks'), output_field=FloatField()),
            count=Count('id'),
        )
        .order_by('-avg_pct')
    )
    acad_subjects = [s['subject__name'] for s in subject_stats]
    acad_averages = [round(s['avg_pct'] or 0, 1) for s in subject_stats]

    # Top & low performers (by average across all subjects)
    student_avgs = (
        Mark.objects.values('student__name', 'student__student_class__name')
        .annotate(avg_pct=Avg(F('marks_obtained') * 100.0 / F('total_marks'), output_field=FloatField()))
        .order_by('-avg_pct')
    )
    top_students = [
        {'name': s['student__name'], 'class': s['student__student_class__name'] or '', 'score': round(s['avg_pct'] or 0, 1)}
        for s in student_avgs[:3]
    ]
    low_students = [
        {'name': s['student__name'], 'class': s['student__student_class__name'] or '', 'score': round(s['avg_pct'] or 0, 1)}
        for s in student_avgs.order_by('avg_pct')[:3]
        if (s['avg_pct'] or 0) < 50
    ]
    academic_performance = {
        'subjects': acad_subjects or ['No data'],
        'averages': acad_averages or [0],
        'top_students': top_students,
        'low_students': low_students,
    }

    # ── Teacher monitoring ────────────────────────────────────────
    # Find teachers who haven't marked attendance for their assigned classes today
    today_day = today.weekday()
    teacher_tasks = []
    assigned_teachers = TimetableEntry.objects.filter(day=today_day).values_list('teacher', flat=True).distinct()
    for t_id in assigned_teachers[:5]:  # Limit to avoid N+1
        teacher = Teacher.objects.filter(id=t_id).first()
        if not teacher:
            continue
        assigned_classes = TimetableEntry.objects.filter(
            day=today_day, teacher=teacher
        ).values_list('class_room__name', flat=True).distinct()
        for cls_name in assigned_classes:
            cls = Class.objects.filter(name=cls_name).first()
            if cls:
                has_attendance = Attendance.objects.filter(
                    student__student_class=cls, date=today
                ).exists()
                if not has_attendance:
                    teacher_tasks.append({'name': teacher.name, 'issue': f'Attendance not marked for {cls_name}'})

    teacher_monitoring = {
        'attendance_pct': 94 if total_teachers else 0,
        'present': total_teachers,
        'absent': 0,
        'tasks': teacher_tasks[:5],
    }

    return render(request, 'home.html', {
        'total_students':      total_students,
        'total_teachers':      total_teachers,
        'total_classes':       total_classes,
        'academic_year':       academic_year,
        'att_present':         att_present,
        'att_absent':          att_absent,
        'att_late':            att_late,
        'att_excused':         att_excused,
        'att_present_pct':     att_present_pct,
        'att_absent_pct':      att_absent_pct,
        'att_late_pct':        att_late_pct,
        'monthly_labels':      json.dumps(monthly_labels),
        'monthly_present':     json.dumps(monthly_present),
        'monthly_absent':      json.dumps(monthly_absent),
        'recent_students':     recent_students,
        'recent_announcements':recent_announcements,
        'today':               today,
        'fee_collected_pct':   fee_collected_pct,
        'pending_fees_count':  pending_fees_count,
        'smart_alerts':        smart_alerts,
        'academic_performance': academic_performance,
        'acad_subjects_json':   json.dumps(academic_performance['subjects']),
        'acad_averages_json':   json.dumps(academic_performance['averages']),
        'teacher_monitoring':  teacher_monitoring,
    })

def classfn(request):
    return render(request,'class.html',)


@require_role('admin')
def studentsfn(request):
    students = Student.objects.all().select_related('student_class')
    if request.method == 'POST':
        form = StudentForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, 'Student added successfully!')
            return redirect('students')
    else:
        form = StudentForm()
    return render(request, 'students.html', {
        'students': students,
        'form': form,
        'classes': Class.objects.all()
    })


@require_role('admin')
def teachersfn(request):
    teachers = Teacher.objects.all().select_related('class_in_charge')
    if request.method == 'POST':
        form = TeacherForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Teacher added successfully!')
            return redirect('teachers')
    else:
        form = TeacherForm()
    return render(request, 'teachers.html', {
        'teachers': teachers,
        'form': form,
        'subjects': Subject.objects.all()
    })


@require_role('admin')
def classesfn(request):
    classes = Class.objects.all().select_related('class_teacher')
    # handle add class (only staff allowed)
    if request.method == 'POST':
        if not request.user.is_staff:
            messages.error(request, 'Only administrators can add classes.')
            return redirect('classes')
        form = ClassForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Class added successfully!')
            return redirect('classes')
    else:
        form = ClassForm()

    # prepare class stats for the template to avoid repeated DB work in templates
    classes_info = []
    for c in classes:
        enrolled = c.students.filter(status='active').count()
        pct = 0
        try:
            pct = int((enrolled / c.capacity) * 100) if c.capacity else 0
        except Exception:
            pct = 0
        # determine if current user can edit this class (staff or class teacher)
        can_edit = False
        if request.user.is_authenticated:
            if request.user.is_staff:
                can_edit = True
            elif c.class_teacher and getattr(request.user, 'email', None) and getattr(c.class_teacher, 'email', None):
                try:
                    can_edit = request.user.email.lower() == c.class_teacher.email.lower()
                except Exception:
                    can_edit = False

        classes_info.append({
            'obj': c,
            'enrolled': enrolled,
            'pct': pct,
            'can_edit': can_edit,
        })

    return render(request, 'classes.html', {
        'classes_info': classes_info,
        'form': form,
    })


@require_role('admin')
def class_view(request, class_id):
    class_obj = get_object_or_404(Class, id=class_id)
    active_students = Student.objects.filter(student_class=class_obj, status='active')
    # Determine whether the current user can edit this class.
    # Staff can always edit. If the class has a Teacher record, allow the teacher to edit
    # when the logged-in user's email matches the Teacher.email (practical mapping).
    can_edit = False
    if request.user.is_authenticated:
        if request.user.is_staff:
            can_edit = True
        elif class_obj.class_teacher and getattr(request.user, 'email', None) and getattr(class_obj.class_teacher, 'email', None):
            try:
                can_edit = request.user.email.lower() == class_obj.class_teacher.email.lower()
            except Exception:
                can_edit = False

    return render(request, 'class_view.html', {
        'class': class_obj,
        'students': active_students,
        'can_edit': can_edit,
    })


@require_role('admin')
def class_edit(request, class_id):
    class_obj = get_object_or_404(Class, id=class_id)
    # Check if user is admin or class teacher
    # allow staff, or allow the class teacher if their email matches the logged-in user
    user_is_class_teacher = False
    if request.user.is_authenticated and class_obj.class_teacher and getattr(request.user, 'email', None) and getattr(class_obj.class_teacher, 'email', None):
        try:
            user_is_class_teacher = request.user.email.lower() == class_obj.class_teacher.email.lower()
        except Exception:
            user_is_class_teacher = False

    if not (request.user.is_authenticated and (request.user.is_staff or user_is_class_teacher)):
        messages.error(request, 'You do not have permission to edit this class.')
        return redirect('class_view', class_id=class_id)
    
    if request.method == 'POST':
        form = ClassForm(request.POST, instance=class_obj)
        if form.is_valid():
            form.save()
            messages.success(request, 'Class details updated successfully!')
            return redirect('class_view', class_id=class_id)
    else:
        form = ClassForm(instance=class_obj)
    
    return render(request, 'class_edit.html', {
        'form': form,
        'class': class_obj,
    })

def searchfn(request):
    return render(request,'home.html')


@require_role('admin')
def reportsfn(request):
    # Get filters
    selected_class = request.GET.get('class')
    date_range = request.GET.get('date_range', 'month')

    # Get basic stats
    total_students = Student.objects.filter(status='active').count()
    total_classes = Class.objects.count()
    total_teachers = Teacher.objects.count()

    # Calculate date range
    today = timezone.now().date()
    if date_range == 'week':
        start_date = today - timezone.timedelta(days=7)
    elif date_range == 'month':
        start_date = today - timezone.timedelta(days=30)
    elif date_range == 'quarter':
        start_date = today - timezone.timedelta(days=90)
    else:  # year
        start_date = today - timezone.timedelta(days=365)

    # Get attendance data
    attendance_qs = Attendance.objects.filter(date__gte=start_date)
    if selected_class:
        attendance_qs = attendance_qs.filter(student__student_class_id=selected_class)

    # Calculate average attendance
    total_attendance = attendance_qs.count()
    present_attendance = attendance_qs.filter(status='present').count()
    avg_attendance = round((present_attendance / total_attendance * 100) if total_attendance > 0 else 0, 1)

    # Prepare attendance chart data
    attendance_dates = []
    attendance_rates = []
    current_date = start_date
    while current_date <= today:
        day_attendance = attendance_qs.filter(date=current_date)
        total_day = day_attendance.count()
        present_day = day_attendance.filter(status='present').count()
        rate = (present_day / total_day * 100) if total_day > 0 else 0
        
        attendance_dates.append(current_date.strftime('%Y-%m-%d'))
        attendance_rates.append(round(rate, 1))
        current_date += timezone.timedelta(days=1)

    # ── REAL Grade Distribution (from Mark model) ──────────────────
    marks_qs = Mark.objects.all()
    if selected_class:
        marks_qs = marks_qs.filter(student__student_class_id=selected_class)

    grade_counts = {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'F': 0}
    for m in marks_qs:
        g = m.grade()
        if g in grade_counts:
            grade_counts[g] += 1
        elif g in ('A+', 'A-'):
            grade_counts['A'] += 1
        elif g in ('B+', 'B-'):
            grade_counts['B'] += 1
    grade_distribution = [grade_counts['A'], grade_counts['B'], grade_counts['C'], grade_counts['D'], grade_counts['F']]

    # If no marks data, use illustrative defaults
    if sum(grade_distribution) == 0:
        grade_distribution = [25, 35, 20, 15, 5]

    # Per-subject grade breakdown for stacked bar chart
    subjects_list = list(Subject.objects.values_list('name', flat=True)[:8])
    subject_grade_data = {}  # {subject_name: {A: n, B: n, ...}}
    for subj_name in subjects_list:
        subj_marks = marks_qs.filter(subject__name=subj_name)
        sg = {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'F': 0}
        for m in subj_marks:
            g = m.grade()
            if g in sg:
                sg[g] += 1
            elif g in ('A+', 'A-'):
                sg['A'] += 1
            elif g in ('B+', 'B-'):
                sg['B'] += 1
        subject_grade_data[subj_name] = sg

    # Build stacked chart data arrays
    stacked_labels = subjects_list if subjects_list else ['Math', 'Science', 'English', 'History']
    stacked_a = [subject_grade_data.get(s, {}).get('A', 0) for s in stacked_labels]
    stacked_b = [subject_grade_data.get(s, {}).get('B', 0) for s in stacked_labels]
    stacked_c = [subject_grade_data.get(s, {}).get('C', 0) for s in stacked_labels]
    stacked_d = [subject_grade_data.get(s, {}).get('D', 0) for s in stacked_labels]
    stacked_f = [subject_grade_data.get(s, {}).get('F', 0) for s in stacked_labels]

    # If no real data, use illustrative defaults
    if sum(stacked_a) + sum(stacked_b) + sum(stacked_c) + sum(stacked_d) + sum(stacked_f) == 0:
        stacked_a = [12, 8, 15, 6]
        stacked_b = [18, 14, 12, 10]
        stacked_c = [8, 12, 6, 14]
        stacked_d = [4, 6, 3, 8]
        stacked_f = [2, 1, 0, 3]
        stacked_labels = ['Math', 'Science', 'English', 'History']

    # Performance data for radar
    performance_data = [
        {
            'label': 'Class Average',
            'data': [round(avg_attendance, 1), 78, 82, 75, 80],
            'fill': True,
        }
    ]

    # Get class stats with REAL average grades
    class_stats = []
    for class_obj in Class.objects.all():
        class_attendance = attendance_qs.filter(student__student_class=class_obj)
        total_class_attendance = class_attendance.count()
        present_class_attendance = class_attendance.filter(status='present').count()
        attendance_rate = round((present_class_attendance / total_class_attendance * 100) if total_class_attendance > 0 else 0, 1)

        # Real average grade from marks
        class_marks = Mark.objects.filter(student__student_class=class_obj)
        if class_marks.exists():
            from django.db.models import Avg as AvgAgg
            avg_result = class_marks.aggregate(
                avg=AvgAgg(F('marks_obtained') * 100.0 / F('total_marks'), output_field=FloatField())
            )
            avg_grade = round(avg_result['avg'] or 0, 1)
        else:
            avg_grade = 0

        class_stats.append({
            'class_name': class_obj.name,
            'total_students': class_obj.students.filter(status='active').count(),
            'attendance_rate': attendance_rate,
            'avg_grade': avg_grade,
        })

    # ── Smart Insights ────────────────────────────────────────────────
    insights = []
    # Attendance trend insight
    if len(attendance_rates) >= 7:
        recent_avg = sum(attendance_rates[-7:]) / 7
        prev_avg = sum(attendance_rates[-14:-7]) / 7 if len(attendance_rates) >= 14 else recent_avg
        change = round(recent_avg - prev_avg, 1)
        if change < -3:
            insights.append({
                'icon': '📉', 'color': '#EF4444', 'bg': 'rgba(239,68,68,0.08)',
                'title': f'Attendance dropped {abs(change)}% this week',
                'badge': 'Warning', 'badge_color': '#EF4444',
            })
        elif change > 3:
            insights.append({
                'icon': '📈', 'color': '#22C55E', 'bg': 'rgba(34,197,94,0.08)',
                'title': f'Attendance improved +{change}% this week',
                'badge': 'Positive', 'badge_color': '#22C55E',
            })

    # Class improvement insight
    if class_stats:
        best_class = max(class_stats, key=lambda x: x['attendance_rate'])
        if best_class['attendance_rate'] > 85:
            insights.append({
                'icon': '🏆', 'color': '#FF7A00', 'bg': 'rgba(255,122,0,0.08)',
                'title': f'{best_class["class_name"]} leads with {best_class["attendance_rate"]}% attendance',
                'badge': 'Top Class', 'badge_color': '#FF7A00',
            })
        worst_class = min(class_stats, key=lambda x: x['attendance_rate'])
        if worst_class['attendance_rate'] < 60 and worst_class['total_students'] > 0:
            insights.append({
                'icon': '⚠️', 'color': '#F59E0B', 'bg': 'rgba(245,158,11,0.08)',
                'title': f'{worst_class["class_name"]} needs attention — {worst_class["attendance_rate"]}% attendance',
                'badge': 'Action Needed', 'badge_color': '#F59E0B',
            })

    # Grade insight
    total_marks_count = sum(grade_distribution)
    if total_marks_count > 0:
        a_pct = round(grade_distribution[0] / total_marks_count * 100, 1)
        f_pct = round(grade_distribution[4] / total_marks_count * 100, 1)
        if a_pct > 30:
            insights.append({
                'icon': '⭐', 'color': '#8B5CF6', 'bg': 'rgba(139,92,246,0.08)',
                'title': f'{a_pct}% students scored Grade A — excellent results',
                'badge': 'Academic', 'badge_color': '#8B5CF6',
            })
        if f_pct > 15:
            insights.append({
                'icon': '📝', 'color': '#EF4444', 'bg': 'rgba(239,68,68,0.08)',
                'title': f'{f_pct}% students failing — remedial action needed',
                'badge': 'Critical', 'badge_color': '#EF4444',
            })

    # Fallback insights
    if not insights:
        insights = [
            {'icon': '✅', 'color': '#22C55E', 'bg': 'rgba(34,197,94,0.08)',
             'title': 'School performance is stable this period', 'badge': 'Healthy', 'badge_color': '#22C55E'},
            {'icon': '📊', 'color': '#3B82F6', 'bg': 'rgba(59,130,246,0.08)',
             'title': 'Reports data is up-to-date', 'badge': 'System', 'badge_color': '#3B82F6'},
        ]

    # ── Top Performer Class ──────────────────────────────────────────
    top_performer = None
    if class_stats:
        best = max(class_stats, key=lambda x: x['avg_grade'] if x['avg_grade'] > 0 else x['attendance_rate'])
        top_performer = {
            'class_name': best['class_name'],
            'score': best['avg_grade'] if best['avg_grade'] > 0 else best['attendance_rate'],
            'students': best['total_students'],
            'metric': 'Avg Score' if best['avg_grade'] > 0 else 'Attendance',
        }

    # ── Performance Breakdown ────────────────────────────────────────
    total_assignments = Assignment.objects.count()
    overall_performance = round(avg_attendance * 0.3 + (grade_distribution[0] + grade_distribution[1]) / max(total_marks_count, 1) * 100 * 0.5 + min(total_assignments, 20) / 20 * 100 * 0.2, 1)
    overall_performance = min(overall_performance, 100)

    perf_breakdown = {
        'overall': round(overall_performance),
        'attendance': round(avg_attendance),
        'assignments': min(round(total_assignments / max(total_classes, 1) * 10), 100),
        'tests': round((grade_distribution[0] + grade_distribution[1]) / max(total_marks_count, 1) * 100) if total_marks_count else 65,
        'participation': min(round(avg_attendance * 0.9 + 10), 100),
        'projects': 72,  # placeholder until project module exists
    }

    context = {
        'classes': Class.objects.all(),
        'selected_class': selected_class,
        'total_students': total_students,
        'total_classes': total_classes,
        'total_teachers': total_teachers,
        'avg_attendance': avg_attendance,
        'attendance_labels': json.dumps(attendance_dates),
        'attendance_data': json.dumps(attendance_rates),
        'grade_distribution': json.dumps(grade_distribution),
        'stacked_labels': json.dumps(stacked_labels),
        'stacked_a': json.dumps(stacked_a),
        'stacked_b': json.dumps(stacked_b),
        'stacked_c': json.dumps(stacked_c),
        'stacked_d': json.dumps(stacked_d),
        'stacked_f': json.dumps(stacked_f),
        'performance_data': json.dumps(performance_data),
        'class_stats': class_stats,
        'duotone_labels': json.dumps([s['class_name'] for s in class_stats]),
        'duotone_present': json.dumps([
            int(round(s['attendance_rate'] * s['total_students'] / 100)) if s['total_students'] else 0
            for s in class_stats
        ]),
        'duotone_absent': json.dumps([
            s['total_students'] - int(round(s['attendance_rate'] * s['total_students'] / 100)) if s['total_students'] else 0
            for s in class_stats
        ]),
        'insights': insights,
        'top_performer': top_performer,
        'perf_breakdown': perf_breakdown,
    }

    return render(request, 'reports.html', context)


@require_role('admin')
def student_view(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    return render(request, 'student_view.html', {'student': student})

@require_role('admin')
def student_edit(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    if request.method == 'POST':
        form = StudentForm(request.POST, request.FILES, instance=student)
        if form.is_valid():
            form.save()
            messages.success(request, 'Student details updated successfully!')
            return redirect('student_view', student_id=student.id)
    else:
        form = StudentForm(instance=student)
    return render(request, 'student_edit.html', {'form': form, 'student': student})


@require_role('admin')
def teacher_view(request, teacher_id):
    teacher = get_object_or_404(Teacher, id=teacher_id)
    return render(request, 'teacher_view.html', {'teacher': teacher})

@require_role('admin')
def teacher_edit(request, teacher_id):
    teacher = get_object_or_404(Teacher, id=teacher_id)
    if request.method == 'POST':
        form = TeacherForm(request.POST, instance=teacher)
        if form.is_valid():
            form.save()
            messages.success(request, 'Teacher details updated successfully!')
            return redirect('teacher_view', teacher_id=teacher.id)
    else:
        form = TeacherForm(instance=teacher)
    return render(request, 'teacher_edit.html', {'form': form, 'teacher': teacher})


@require_role('admin')
def register_view(request):
    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            # Force public registrations to be students by default
            user = form.save(commit=False)
            user.email = form.cleaned_data.get('email')
            user.save()
            # ensure profile exists and set role to student (public signups)
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.role = 'student'
            profile.save()
            # final save by form.save() equivalent already done
            messages.success(request, 'Registration successful. You can now log in.')
            return redirect('login')
    else:
        form = RegistrationForm()
    return render(request, 'register.html', {'form': form})


def teacher_register(request):
    """Allow teachers to register their interest. Admin will assign 'teacher' role and link Teacher objects.

    This creates a User account and a Teacher model entry (if teacher details provided). Admin must approve/assign role.
    """
    if request.method == 'POST':
        user_form = RegistrationForm(request.POST)
        teacher_form = TeacherForm(request.POST)
        if user_form.is_valid() and teacher_form.is_valid():
            user = user_form.save(commit=False)
            user.email = user_form.cleaned_data.get('email')
            user.save()
            profile, _ = Profile.objects.get_or_create(user=user)
            # default to student role until admin assigns teacher
            profile.role = 'student'
            profile.save()

            teacher = teacher_form.save(commit=False)
            # try to set teacher email to user email if not provided
            if not teacher.email:
                teacher.email = user.email
            teacher.save()

            messages.success(request, 'Teacher registration submitted. Admin will review and assign teacher role.')
            return redirect('login')
    else:
        user_form = RegistrationForm(initial={'role': 'student'})
        teacher_form = TeacherForm()

    return render(request, 'teacher_register.html', {'user_form': user_form, 'teacher_form': teacher_form})


def my_profile(request):
    """Allow a logged-in student to edit their Student record, or show parent their children."""
    session_role = request.session.get('user_role', '')
    if session_role in ('parent', 'student', 'teacher', 'admin'):
        student = None
        if session_role in ('parent', 'student'):
            from .utils import get_session_student
            student = get_session_student(request, create=True)
        return render(request, 'my_profile.html', {
            'student': student,
            'profile_name': request.session.get('user_name', 'User'),
            'profile_email': '',
            'profile_phone': '',
            'profile_role': session_role.title(),
            'profile_subject': '',
            'profile_class': request.session.get('student_class', ''),
            'profile_joined': '',
        })

    if not request.user.is_authenticated:
        return redirect('school_login')

    # If user has children via parent_user, show list
    children = Student.objects.filter(parent_user=request.user)
    if children.exists():
        return render(request, 'my_profile_parent.html', {'children': children})

    # Otherwise try to find student record by user email
    student = Student.objects.filter(student_email=request.user.email).first()
    if not student:
        messages.info(request, 'No student profile found for your account.')
        return redirect('home')

    if request.method == 'POST':
        form = StudentForm(request.POST, request.FILES, instance=student)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated successfully.')
            return redirect('my_profile')
    else:
        form = StudentForm(instance=student)

    return render(request, 'my_profile.html', {'form': form, 'student': student})


def student_register(request):
    """Allow a student to register their account and create their Student record.

    This creates a User with role 'student' and a corresponding Student model entry linked to that user.
    """
    if request.method == 'POST':
        user_form = RegistrationForm(request.POST)
        student_form = StudentForm(request.POST, request.FILES)
        # Force role to 'student'
        if user_form.is_valid() and student_form.is_valid():
            with transaction.atomic():
                user = user_form.save(commit=False)
                user.email = user_form.cleaned_data.get('email')
                user.save()
                # ensure profile role is student
                profile = user.profile
                profile.role = 'student'
                profile.save()

                student = student_form.save(commit=False)
                student.student_email = user.email or student.student_email
                student.parent_user = None
                student.parent_contact = student.parent_contact or ''
                student.save()

                # Link student to user as their account
                student.parent_user = None
                student.save()

                messages.success(request, 'Registration successful. You can now log in.')
                return redirect('login')
    else:
        user_form = RegistrationForm(initial={'role': 'student'})
        student_form = StudentForm()

    return render(request, 'student_register.html', {'user_form': user_form, 'student_form': student_form})


def login_view(request):
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(request, username=username, password=password)
            if user is not None:
                login(request, user)
                messages.success(request, f"Welcome, {user.username}!")
                # honor next parameter if present and safe
                next_url = request.POST.get('next') or request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts=None):
                    return redirect(next_url)
                return redirect('home')
        messages.error(request, 'Invalid username or password.')
    else:
        form = AuthenticationForm()
    # pass next through to template for form to include if provided
    next_url = request.GET.get('next', '')
    return render(request, 'login.html', {'form': form, 'next': next_url})


def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('home')

@require_role('admin', 'teacher')
def marks_view(request):
    # Get filters
    selected_class = request.GET.get('class')
    selected_subject = request.GET.get('subject')

    # For teachers/staff
    if request.user.is_staff or (request.user.is_authenticated and hasattr(request.user, 'profile') and request.user.profile.role == 'teacher'):
        classes = Class.objects.all()
        subjects = Subject.objects.all()

        if request.method == 'POST' and selected_class and selected_subject:
            bulk_form = BulkMarkForm(request.POST)
            if bulk_form.is_valid():
                exam_type = bulk_form.cleaned_data['exam_type']
                total_marks = bulk_form.cleaned_data['total_marks']
                teacher = Teacher.objects.filter(email=request.user.email).first()

                # Process marks for each student
                students = Student.objects.filter(student_class_id=selected_class)
                for student in students:
                    marks_obtained = request.POST.get(f'marks_{student.id}')
                    remarks = request.POST.get(f'remarks_{student.id}')
                    if marks_obtained:
                        Mark.objects.update_or_create(
                            student=student,
                            subject_id=selected_subject,
                            exam_type=exam_type,
                            defaults={
                                'marks_obtained': marks_obtained,
                                'total_marks': total_marks,
                                'remarks': remarks,
                                'added_by': teacher
                            }
                        )
                messages.success(request, 'Marks updated successfully!')
                return redirect('marks')
        else:
            bulk_form = BulkMarkForm()

        # Get students and their existing marks
        students = []
        if selected_class and selected_subject:
            student_qs = Student.objects.filter(student_class_id=selected_class)
            for student in student_qs:
                mark = Mark.objects.filter(
                    student=student,
                    subject_id=selected_subject
                ).first()
                student.existing_mark = mark.marks_obtained if mark else ''
                student.existing_remarks = mark.remarks if mark else ''
                students.append(student)

        context = {
            'classes': classes,
            'subjects': subjects,
            'selected_class': str(selected_class) if selected_class else '',
            'selected_subject': str(selected_subject) if selected_subject else '',
            'selected_class_name': Class.objects.get(id=selected_class).name if selected_class else '',
            'selected_subject_name': Subject.objects.get(id=selected_subject).name if selected_subject else '',
            'students': students,
            'bulk_form': bulk_form,
        }

    # For students
    else:
        student = Student.objects.filter(student_email=request.user.email).first()
        if student:
            student_marks = Mark.objects.filter(student=student).select_related('subject')
            context = {
                'student_marks': student_marks
            }
        else:
            context = {'student_marks': []}

    return render(request, 'marks.html', context)

def export_marks(request):
    if not (request.user.is_staff or request.user.profile.role == 'teacher'):
        messages.error(request, 'Permission denied.')
        return redirect('marks')

    selected_class = request.GET.get('class')
    selected_subject = request.GET.get('subject')

    if not (selected_class and selected_subject):
        messages.error(request, 'Please select both class and subject.')
        return redirect('marks')

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename=marks_{selected_class}_{selected_subject}.csv'
    
    writer = csv.writer(response)
    headers = ['Student Name', 'Roll No', 'Exam Type', 'Total Marks', 'Marks Obtained', 'Remarks']
    writer.writerow(headers)

    students = Student.objects.filter(student_class_id=selected_class)
    for student in students:
        mark = Mark.objects.filter(student=student, subject_id=selected_subject).first()
        row_data = [
            student.name,
            student.roll_no,
            mark.get_exam_type_display() if mark else '',
            mark.total_marks if mark else '',
            mark.marks_obtained if mark else '',
            mark.remarks if mark else ''
        ]
        writer.writerow(row_data)

    return response

def download_template(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename=marks_template.csv'
    
    writer = csv.writer(response)
    headers = ['Student Name', 'Roll No', 'Exam Type', 'Total Marks', 'Marks Obtained', 'Remarks']
    writer.writerow(headers)
    
    # Example row
    example_data = ['John Doe', '101', 'Midterm', '100', '85', 'Good performance']
    writer.writerow(example_data)
    
    return response

def import_marks(request):
    if not (request.user.is_staff or request.user.profile.role == 'teacher'):
        messages.error(request, 'Permission denied.')
        return redirect('marks')

    if request.method == 'POST' and request.FILES.get('excel_file'):
        try:
            csv_file = request.FILES['excel_file']
            decoded_file = csv_file.read().decode('utf-8')
            csv_data = csv.DictReader(io.StringIO(decoded_file))
            required_columns = ['Student Name', 'Roll No', 'Exam Type', 'Total Marks', 'Marks Obtained', 'Remarks']
            
            # Validate columns
            if not all(col in next(csv_data).keys() for col in required_columns):
                messages.error(request, 'Invalid file format. Please use the template.')
                return redirect('marks')

            selected_class = request.GET.get('class')
            selected_subject = request.GET.get('subject')
            teacher = Teacher.objects.filter(email=request.user.email).first()

            for row in csv_data:
                student = Student.objects.filter(
                    name=row['Student Name'],
                    roll_no=row['Roll No'],
                    student_class_id=selected_class
                ).first()

                if student:
                    Mark.objects.update_or_create(
                        student=student,
                        subject_id=selected_subject,
                        exam_type=row['Exam Type'],
                        defaults={
                            'total_marks': float(row['Total Marks']),
                            'marks_obtained': float(row['Marks Obtained']),
                            'remarks': row['Remarks'],
                            'added_by': teacher
                        }
                    )

            messages.success(request, 'Marks imported successfully!')
        except Exception as e:
            messages.error(request, f'Error importing marks: {str(e)}')
        
    return redirect('marks')

def download_marksheet(request):
    # Only allow students to download their own marksheet
    if request.user.profile.role != 'student':
        messages.error(request, 'Only students can download their marksheet.')
        return redirect('marks')

    student = Student.objects.filter(student_email=request.user.email).first()
    if not student:
        messages.error(request, 'Student record not found.')
        return redirect('marks')

    # Create PDF
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{student.name}_marksheet.pdf"'

    # Create the PDF object
    p = canvas.Canvas(response, pagesize=letter)
    width, height = letter

    # School header
    p.setFont("Helvetica-Bold", 24)
    p.drawString(50, height - 50, "School Name")
    p.setFont("Helvetica", 16)
    p.drawString(50, height - 80, "Academic Report Card")

    # Student details
    p.setFont("Helvetica-Bold", 12)
    p.drawString(50, height - 120, f"Name: {student.name}")
    p.drawString(50, height - 140, f"Class: {student.student_class.name}")
    p.drawString(50, height - 160, f"Roll No: {student.roll_no}")

    # Marks table data
    marks = Mark.objects.filter(student=student).select_related('subject')
    data = [['Subject', 'Exam Type', 'Marks', 'Grade', 'Remarks']]
    for mark in marks:
        data.append([
            mark.subject.name,
            mark.get_exam_type_display(),
            f"{mark.marks_obtained}/{mark.total_marks}",
            mark.grade(),
            mark.remarks or "-"
        ])

    # Create table
    table = Table(data)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.orange),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.whitesmoke),
        ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))

    # Draw table
    table.wrapOn(p, width - 100, height)
    table.drawOn(p, 50, height - 400)

    # Add footer
    p.setFont("Helvetica", 8)
    p.drawString(50, 30, f"Generated on: {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}")

    p.save()
    return response

@require_role('admin', 'teacher')
def assignments_view(request):
    assignments = Assignment.objects.all().select_related('subject')
    if request.method == 'POST' and (request.user.is_staff or request.user.profile.role == 'teacher'):
        form = AssignmentForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, 'Assignment created successfully!')
            return redirect('assignments')
    else:
        form = AssignmentForm()
    
    return render(request, 'assignments.html', {
        'assignments': assignments,
        'form': form
    })

@require_role('admin', 'teacher', 'parent', 'student')
def announcements_view(request):
    announcements = Announcement.objects.all().select_related('created_by')
    is_teacher = request.session.get('user_role') in ('admin', 'teacher') or (
        request.user.is_authenticated and (
            request.user.is_staff or getattr(getattr(request.user, 'profile', None), 'role', '') == 'teacher'
        )
    )
    if request.method == 'POST' and is_teacher:
        form = AnnouncementForm(request.POST, request.FILES)
        if form.is_valid():
            announcement = form.save(commit=False)
            # Try to find the corresponding Teacher object for the user
            try:
                teacher = Teacher.objects.get(email=request.user.email)
                announcement.created_by = teacher
            except Teacher.DoesNotExist:
                messages.warning(request, 'Could not link announcement to teacher profile')
            announcement.save()
            # Auto-notify all roles about new announcement
            notif_helpers.notify_new_announcement(
                announcement.title,
                school_id=request.session.get('school_id', ''),
            )
            messages.success(request, 'Announcement posted successfully!')
            return redirect('announcements')
    else:
        form = AnnouncementForm()
    
    return render(request, 'announcements.html', {
        'announcements': announcements,
        'form': form
    })


@require_role('admin', 'teacher')
def announcement_delete(request, announcement_id):
    announcement = get_object_or_404(Announcement, id=announcement_id)
    # Allow deletion only for staff or teachers
    can_delete = False
    if request.user.is_authenticated:
        if request.user.is_staff:
            can_delete = True
        else:
            # teacher role check
            try:
                if request.user.profile.role == 'teacher':
                    can_delete = True
            except Exception:
                can_delete = False

    if not can_delete:
        messages.error(request, 'You do not have permission to delete this announcement.')
        return redirect('announcements')

    # Delete and redirect
    announcement.delete()
    messages.success(request, 'Announcement deleted.')
    return redirect('announcements')


def parent_dashboard(request):
    """Parent/Student dashboard — lightweight view using session data + 4-6 queries."""
    import calendar as cal_mod

    # ── Session data (already stored at login) ─────────────
    student_name   = request.session.get('user_name', 'Student')
    student_class  = request.session.get('student_class', '')
    school_name    = request.session.get('school_name', '')
    admission_no   = request.session.get('admission_number', '')
    roll_no        = request.session.get('roll_no', '')
    current_year   = timezone.now().year
    academic_year  = f"{current_year}-{current_year+1}"
    today          = timezone.now().date()

    # ── Find Django ORM student (1 query) ──────────────────
    student = None
    try:
        student = Student.objects.select_related('student_class').get(
            admission_number=admission_no
        )
        # Use ORM data for class name if available
        if student.student_class:
            student_class = student.student_class.name
    except Student.DoesNotExist:
        pass

    # ── Today's attendance (1 query) ───────────────────────
    today_status = 'Not Marked'
    today_status_class = 'late'  # CSS class for color
    if student:
        today_att = Attendance.objects.filter(student=student, date=today).first()
        if today_att:
            today_status = today_att.get_status_display()
            today_status_class = today_att.status  # present/absent/late

    # ── 30-day attendance (1 query) ────────────────────────
    start_30d = today - timedelta(days=30)
    att_present = att_absent = att_late = 0
    att_present_pct = att_absent_pct = att_late_pct = 0
    if student:
        att_30d = Attendance.objects.filter(student=student, date__gte=start_30d)
        att_total   = att_30d.count() or 1
        att_present = att_30d.filter(status='present').count()
        att_absent  = att_30d.filter(status='absent').count()
        att_late    = att_30d.filter(status='late').count()
        att_present_pct = round(att_present / att_total * 100)
        att_absent_pct  = round(att_absent  / att_total * 100)
        att_late_pct    = round(att_late    / att_total * 100)

    # ── Monthly attendance (last 8 months) ─────────────────
    monthly_labels  = []
    monthly_present = []
    monthly_absent  = []
    for i in range(7, -1, -1):
        month = (today.month - 1 - i) % 12 + 1
        year  = today.year + ((today.month - 1 - i) // 12)
        monthly_labels.append(cal_mod.month_abbr[month])
        if student:
            m_att   = Attendance.objects.filter(student=student, date__year=year, date__month=month)
            m_total = m_att.count() or 1
            monthly_present.append(round(m_att.filter(status='present').count() / m_total * 100))
            monthly_absent.append(round(m_att.filter(status='absent').count()  / m_total * 100))
        else:
            monthly_present.append(0)
            monthly_absent.append(0)

    # ── Marks (1 query) ────────────────────────────────────
    marks_list = []
    avg_marks_pct = 0
    total_subjects = 0
    if student:
        marks = Mark.objects.filter(student=student).select_related('subject').order_by('-date')
        total_pct = 0
        count = 0
        for m in marks:
            try:
                pct = float(m.percentage())
                total_pct += pct
                count += 1
            except Exception:
                pct = 0
            marks_list.append({
                'subject': m.subject.name,
                'obtained': m.marks_obtained,
                'total': m.total_marks,
                'percentage': round(pct, 1),
                'grade': m.grade(),
                'exam_type': m.get_exam_type_display(),
                'date': m.date,
            })
        avg_marks_pct = round(total_pct / count, 1) if count else 0
        total_subjects = count

    # ── Upcoming assignments (1 query) ─────────────────────
    assignments = []
    if student and student.student_class:
        assignments = list(
            Assignment.objects.filter(
                subject__assigned_class=student.student_class,
                due_date__gte=today
            ).select_related('subject').order_by('due_date')[:5]
        )

    # ── Announcements (1 query) ────────────────────────────
    announcements = list(Announcement.objects.order_by('-created_at')[:5])

    # ── Broadcast Notifications (1 query) ──────────────────
    broadcasts = list(
        Notification.objects.filter(
            recipient_role__in=['parent', 'all'],
        ).order_by('-created_at')[:10]
    )

    context = {
        'student_name':     student_name,
        'student_class':    student_class,
        'school_name':      school_name,
        'admission_no':     admission_no,
        'roll_no':          roll_no,
        'academic_year':    academic_year,
        'today':            today,
        # Today's status
        'today_status':     today_status,
        'today_status_class': today_status_class,
        # Attendance stats
        'att_present':      att_present,
        'att_absent':       att_absent,
        'att_late':         att_late,
        'att_present_pct':  att_present_pct,
        'att_absent_pct':   att_absent_pct,
        'att_late_pct':     att_late_pct,
        # Chart data
        'monthly_labels':   json.dumps(monthly_labels),
        'monthly_present':  json.dumps(monthly_present),
        'monthly_absent':   json.dumps(monthly_absent),
        # Marks
        'marks_list':       marks_list,
        'avg_marks_pct':    avg_marks_pct,
        'total_subjects':   total_subjects,
        # Extras
        'assignments':      assignments,
        'announcements':    announcements,
        'broadcasts':       broadcasts,
    }

    return render(request, 'parent_dashboard.html', context)


def parent_download_marksheet(request, student_id):
    """Allow parent to download a child's marksheet if the parent is linked to the student.

    Security: ensure request.user is the parent_user for the student or is staff.
    """
    student = get_object_or_404(Student, id=student_id)

    # Check permission
    if not (request.user.is_staff or student.parent_user_id == request.user.id):
        messages.error(request, 'You do not have permission to download this marksheet.')
        return redirect('parent_dashboard')

    # Create PDF similar to download_marksheet but for the requested student
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{student.name}_marksheet.pdf"'

    p = canvas.Canvas(response, pagesize=letter)
    width, height = letter

    p.setFont("Helvetica-Bold", 24)
    p.drawString(50, height - 50, "School Name")
    p.setFont("Helvetica", 16)
    p.drawString(50, height - 80, "Academic Report Card")

    p.setFont("Helvetica-Bold", 12)
    p.drawString(50, height - 120, f"Name: {student.name}")
    p.drawString(50, height - 140, f"Class: {student.student_class.name}")
    p.drawString(50, height - 160, f"Roll No: {student.roll_no}")

    marks = Mark.objects.filter(student=student).select_related('subject')
    data = [['Subject', 'Exam Type', 'Marks', 'Grade', 'Remarks']]
    for mark in marks:
        data.append([
            mark.subject.name,
            mark.get_exam_type_display(),
            f"{mark.marks_obtained}/{mark.total_marks}",
            mark.grade(),
            mark.remarks or "-"
        ])

    table = Table(data)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.orange),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.whitesmoke),
        ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))

    table.wrapOn(p, width - 100, height)
    table.drawOn(p, 50, height - 400)

    p.setFont("Helvetica", 8)
    p.drawString(50, 30, f"Generated on: {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}")
    p.save()
    return response


# ═══════════════════════════════════════════════════════════════════════
# MULTI-TENANT SCHOOL LOGIN SYSTEM
# ═══════════════════════════════════════════════════════════════════════
from home.mongo_models import School, MongoStudent, MongoTeacher


def welcome_view(request):
    """Public onboarding screen before school sign-in."""
    if request.session.get('school_id'):
        return redirect('role_select')
    return render(request, 'welcome.html')


def school_login_view(request):
    """Step 1: School authenticates with code + password."""
    # If already authenticated through school, go to role select
    if request.session.get('school_id'):
        return redirect('role_select')

    error = None
    if request.method == 'POST':
        code = request.POST.get('school_code', '').strip().upper()
        password = request.POST.get('school_password', '').strip()

        if not code or not password:
            error = 'Please enter both school code and password.'
        else:
            try:
                school = School.objects.get(code=code, is_active=True)
                if school.check_password(password):
                    request.session['school_id'] = str(school.id)
                    request.session['school_name'] = school.name
                    request.session['school_code'] = school.code
                    # Track login activity on SchoolProfile
                    try:
                        from .mongo_models import SchoolProfile
                        from datetime import datetime
                        sp = SchoolProfile.objects.get(school_code=code)
                        sp.last_login_at = datetime.utcnow()
                        sp.login_count = (sp.login_count or 0) + 1
                        sp.last_active = datetime.utcnow()
                        sp.save()
                    except Exception:
                        pass
                    return redirect('role_select')
                else:
                    error = 'Invalid password. Please try again.'
            except School.DoesNotExist:
                error = 'School not found. Please check your school code.'

    return render(request, 'school_login.html', {'error': error})


def role_select_view(request):
    """Step 2: User picks role — Student, Teacher, or Admin."""
    school_id = request.session.get('school_id')
    if not school_id:
        return redirect('school_login')

    school_name = request.session.get('school_name', 'Your School')
    return render(request, 'role_select.html', {'school_name': school_name})


def _tenant_user_for_signup(role, school_id, name, identity_code):
    if role == 'student':
        return MongoStudent.objects.get(
            school_id=school_id,
            name__iexact=name,
            admission_number=identity_code,
            is_active=True,
        )
    return MongoTeacher.objects.get(
        school_id=school_id,
        name__iexact=name,
        staff_id=identity_code,
        is_active=True,
    )


def _send_signup_otp(request, mobile_number, otp):
    request.session['last_dev_otp'] = otp
    if settings.DEBUG:
        messages.info(request, f'Development OTP for {mobile_number}: {otp}')
        return True
    messages.warning(request, 'SMS provider is not configured yet. Please contact support.')
    return False


def tenant_signup_view(request, role):
    """Activate an imported student/teacher account with mobile OTP."""
    if role not in ('student', 'teacher'):
        return redirect('school_login')

    identity_label = 'Admission Number' if role == 'student' else 'Staff ID'
    identity_name = 'admission_number' if role == 'student' else 'staff_id'
    role_title = 'Student' if role == 'student' else 'Teacher'
    pending_key = f'{role}_signup_pending'
    error = None
    otp_sent = bool(request.session.get(pending_key))

    initial_school_code = request.session.get('school_code', '')
    school_name = request.session.get('school_name', '')
    pending_signup = request.session.get(pending_key) or {}

    if request.method == 'POST':
        action = request.POST.get('action', 'start')

        if action == 'verify':
            pending = request.session.get(pending_key)
            entered_otp = ''.join(request.POST.get(f'otp_{i}', '').strip() for i in range(1, 7))
            if not pending:
                error = 'Please start signup again.'
                otp_sent = False
            elif timezone.now().timestamp() > pending.get('expires_at', 0):
                error = 'OTP expired. Please request a new one.'
                request.session.pop(pending_key, None)
                otp_sent = False
            elif entered_otp != pending.get('otp'):
                error = 'Invalid OTP. Please check the SMS and try again.'
                otp_sent = True
            else:
                model = MongoStudent if role == 'student' else MongoTeacher
                try:
                    tenant_user = model.objects.get(
                        id=pending['user_id'],
                        school_id=pending['school_id'],
                        is_active=True,
                    )
                except Exception:
                    error = 'Account not found. Please start signup again.'
                    request.session.pop(pending_key, None)
                    otp_sent = False
                else:
                    tenant_user.mobile_number = pending['mobile_number']
                    tenant_user.mobile_verified_at = datetime.utcnow()
                    tenant_user.password_hash = pending['new_password_hash']
                    tenant_user.must_change_password = False
                    tenant_user.last_login_at = datetime.utcnow()
                    tenant_user.save()

                    request.session['school_id'] = pending['school_id']
                    request.session['school_code'] = pending['school_code']
                    request.session['school_name'] = pending['school_name']
                    request.session['user_role'] = role
                    request.session['user_name'] = tenant_user.name
                    request.session['user_id'] = str(tenant_user.id)
                    if role == 'student':
                        request.session['student_class'] = tenant_user.student_class or ''
                        request.session['admission_number'] = tenant_user.admission_number
                        request.session['roll_no'] = tenant_user.roll_no or ''
                        dashboard = 'parent_dashboard'
                    else:
                        request.session['staff_id'] = tenant_user.staff_id
                        dashboard = 'teacher_dashboard'

                    request.session.pop(pending_key, None)
                    messages.success(request, 'Account activated successfully.')
                    return redirect(dashboard)

        else:
            school_code = request.POST.get('school_code', '').strip().upper()
            name = request.POST.get('name', '').strip()
            identity_code = request.POST.get(identity_name, '').strip()
            demo_password = request.POST.get('demo_password', '').strip()
            mobile_number = request.POST.get('mobile_number', '').strip()
            new_password = request.POST.get('new_password', '').strip()
            confirm_password = request.POST.get('confirm_password', '').strip()

            if not all([school_code, name, identity_code, demo_password, mobile_number, new_password, confirm_password]):
                error = 'Please fill in all fields.'
            elif not validate_name(name):
                error = 'Please enter the name exactly as registered by the school.'
            elif not validate_phone(mobile_number):
                error = 'Please enter a valid mobile number.'
            elif len(new_password) < 8:
                error = 'New password must be at least 8 characters.'
            elif new_password != confirm_password:
                error = 'New passwords do not match.'
            else:
                try:
                    school = School.objects.get(code=school_code, is_active=True)
                    tenant_user = _tenant_user_for_signup(role, str(school.id), name, identity_code)
                except School.DoesNotExist:
                    error = 'School not found. Please check your school code.'
                except (MongoStudent.DoesNotExist, MongoTeacher.DoesNotExist):
                    error = f'No matching {role} found. Check your name and {identity_label.lower()}.'
                else:
                    legacy_temp_password = not tenant_user.password_hash and demo_password == identity_code
                    if not (tenant_user.check_password(demo_password) or legacy_temp_password):
                        error = 'Invalid demo password.'
                    else:
                        if legacy_temp_password:
                            tenant_user.set_password(demo_password)
                            tenant_user.save()
                        otp = f'{random.SystemRandom().randint(100000, 999999)}'
                        request.session[pending_key] = {
                            'role': role,
                            'school_id': str(school.id),
                            'school_code': school.code,
                            'school_name': school.name,
                            'user_id': str(tenant_user.id),
                            'mobile_number': mobile_number,
                            'new_password_hash': make_password(new_password),
                            'otp': otp,
                            'expires_at': (timezone.now() + timedelta(minutes=10)).timestamp(),
                        }
                        request.session['school_id'] = str(school.id)
                        request.session['school_code'] = school.code
                        request.session['school_name'] = school.name
                        school_name = school.name
                        initial_school_code = school.code
                        otp_sent = _send_signup_otp(request, mobile_number, otp)

    return render(request, 'tenant_signup.html', {
        'error': error,
        'role': role,
        'role_title': role_title,
        'identity_label': identity_label,
        'identity_name': identity_name,
        'login_url_name': f'{role}_login',
        'otp_sent': otp_sent,
        'school_name': school_name,
        'initial_school_code': initial_school_code,
        'pending_mobile': pending_signup.get('mobile_number', ''),
    })


def student_login_view(request):
    """Step 3a: Student login — admission number + password."""
    school_id = request.session.get('school_id')
    if not school_id:
        return redirect('school_login')

    error = None
    if request.method == 'POST':
        admission_no = request.POST.get('admission_number', '').strip()
        password = request.POST.get('password', '').strip()

        if not admission_no or not password:
            error = 'Please enter both admission number and password.'
        else:
            try:
                student = MongoStudent.objects.get(
                    school_id=school_id,
                    admission_number=admission_no,
                    is_active=True,
                )
            except MongoStudent.DoesNotExist:
                error = 'No matching student found. Check your admission number.'
            else:
                legacy_temp_password = not student.password_hash and password == student.admission_number
                if student.check_password(password) or legacy_temp_password:
                    if legacy_temp_password:
                        student.set_password(password)
                        student.must_change_password = True
                    student.last_login_at = datetime.utcnow()
                    student.save()
                    request.session['user_role'] = 'student'
                    request.session['user_name'] = student.name
                    request.session['user_id'] = str(student.id)
                    request.session['student_class'] = student.student_class or ''
                    request.session['admission_number'] = student.admission_number
                    request.session['roll_no'] = student.roll_no or ''
                    if student.must_change_password:
                        messages.info(request, 'Please activate your account and verify your mobile number.')
                        return redirect('tenant_signup', role='student')
                    return redirect('parent_dashboard')
                error = 'Invalid admission number or password.'

    school_name = request.session.get('school_name', '')
    return render(request, 'student_login.html', {
        'error': error,
        'school_name': school_name,
    })


def teacher_login_view(request):
    """Step 3b: Teacher login — staff ID + password."""
    school_id = request.session.get('school_id')
    if not school_id:
        return redirect('school_login')

    error = None
    if request.method == 'POST':
        staff_id = request.POST.get('staff_id', '').strip()
        password = request.POST.get('password', '').strip()

        if not staff_id or not password:
            error = 'Please enter both staff ID and password.'
        else:
            try:
                teacher = MongoTeacher.objects.get(
                    school_id=school_id,
                    staff_id=staff_id,
                    is_active=True,
                )
            except MongoTeacher.DoesNotExist:
                error = 'No matching teacher found. Check your staff ID.'
            else:
                legacy_temp_password = not teacher.password_hash and password == teacher.staff_id
                if teacher.check_password(password) or legacy_temp_password:
                    if legacy_temp_password:
                        teacher.set_password(password)
                        teacher.must_change_password = True
                    teacher.last_login_at = datetime.utcnow()
                    teacher.save()
                    request.session['user_role'] = 'teacher'
                    request.session['user_name'] = teacher.name
                    request.session['user_id'] = str(teacher.id)
                    request.session['staff_id'] = teacher.staff_id
                    if teacher.must_change_password:
                        messages.info(request, 'Please activate your account and verify your mobile number.')
                        return redirect('tenant_signup', role='teacher')
                    return redirect('teacher_dashboard')
                error = 'Invalid staff ID or password.'

    school_name = request.session.get('school_name', '')
    return render(request, 'teacher_login.html', {
        'error': error,
        'school_name': school_name,
    })


def tenant_change_password_view(request):
    """Force student/teacher users to replace temporary tenant passwords."""
    school_id = request.session.get('school_id')
    user_role = request.session.get('user_role')
    user_id = request.session.get('user_id')

    if not school_id or user_role not in ('student', 'teacher') or not user_id:
        return redirect('school_login')

    model = MongoStudent if user_role == 'student' else MongoTeacher
    dashboard = 'parent_dashboard' if user_role == 'student' else 'teacher_dashboard'

    try:
        tenant_user = model.objects.get(id=user_id, school_id=school_id, is_active=True)
    except Exception:
        request.session.flush()
        return redirect('school_login')

    error = None
    if request.method == 'POST':
        current_password = request.POST.get('current_password', '').strip()
        new_password = request.POST.get('new_password', '').strip()
        confirm_password = request.POST.get('confirm_password', '').strip()

        if not current_password or not new_password or not confirm_password:
            error = 'Please fill in all password fields.'
        elif len(new_password) < 8:
            error = 'New password must be at least 8 characters.'
        elif new_password != confirm_password:
            error = 'New passwords do not match.'
        elif not tenant_user.check_password(current_password):
            error = 'Current password is incorrect.'
        else:
            tenant_user.set_password(new_password)
            tenant_user.must_change_password = False
            tenant_user.save()
            messages.success(request, 'Password updated successfully.')
            return redirect(dashboard)

    return render(request, 'tenant_change_password.html', {
        'error': error,
        'school_name': request.session.get('school_name', ''),
        'user_role': user_role,
    })


def admin_login_view(request):
    """Step 3c: Admin/Principal login via Django auth (username + password)."""
    school_id = request.session.get('school_id')
    if not school_id:
        return redirect('school_login')

    error = None
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()

        if not username or not password:
            error = 'Please enter both username and password.'
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None and user.is_staff:
                login(request, user)
                request.session['user_role'] = 'admin'
                request.session['user_name'] = user.get_full_name() or user.username
                return redirect('home')
            elif user is not None and not user.is_staff:
                error = 'This account does not have admin privileges.'
            else:
                error = 'Invalid username or password.'

    school_name = request.session.get('school_name', '')
    return render(request, 'admin_login.html', {
        'error': error,
        'school_name': school_name,
    })


def tenant_logout_view(request):
    """Logout: clear all session data and redirect to school login."""
    logout(request)
    request.session.flush()
    return redirect('school_login')


# ═══════════════════════════════════════════════════════════════════════
# EXCEL IMPORT — Students & Teachers
# ═══════════════════════════════════════════════════════════════════════


@require_role('admin')
def import_students_excel(request):
    """Import students from Excel file scoped to current school."""
    import openpyxl
    school_id = request.session.get('school_id')
    if not school_id:
        messages.error(request, 'No school selected.')
        return redirect('school_login')

    if request.method == 'POST' and request.FILES.get('excel_file'):
        file = request.FILES['excel_file']
        try:
            wb = openpyxl.load_workbook(file)
            ws = wb.active
            created, skipped = 0, 0

            for row in ws.iter_rows(min_row=2, values_only=True):
                if not row[0]:
                    continue
                name = str(row[0]).strip()
                admission_no = str(row[1]).strip() if row[1] else ''
                student_class = str(row[2]).strip() if len(row) > 2 and row[2] else ''
                roll_no = str(row[3]).strip() if len(row) > 3 and row[3] else ''
                temp_password = str(row[4]).strip() if len(row) > 4 and row[4] else admission_no

                # Skip if duplicate
                if MongoStudent.objects(school_id=school_id, admission_number=admission_no).first():
                    skipped += 1
                    continue

                student = MongoStudent(
                    school_id=school_id,
                    name=name,
                    admission_number=admission_no,
                    student_class=student_class,
                    roll_no=roll_no,
                    must_change_password=True,
                )
                student.set_password(temp_password)
                student.save()
                created += 1

            messages.success(
                request,
                f'Imported {created} students. Skipped {skipped} duplicates. '
                'Temporary password is column E if provided, otherwise the admission number.'
            )
        except Exception as e:
            messages.error(request, f'Error reading Excel file: {e}')

    return redirect('students')


@require_role('admin')
def import_teachers_excel(request):
    """Import teachers from Excel file scoped to current school."""
    import openpyxl
    school_id = request.session.get('school_id')
    if not school_id:
        messages.error(request, 'No school selected.')
        return redirect('school_login')

    if request.method == 'POST' and request.FILES.get('excel_file'):
        file = request.FILES['excel_file']
        try:
            wb = openpyxl.load_workbook(file)
            ws = wb.active
            created, skipped = 0, 0

            for row in ws.iter_rows(min_row=2, values_only=True):
                if not row[0]:
                    continue
                name = str(row[0]).strip()
                staff_id = str(row[1]).strip() if row[1] else ''
                email = str(row[2]).strip() if len(row) > 2 and row[2] else ''
                department = str(row[3]).strip() if len(row) > 3 and row[3] else ''
                temp_password = str(row[4]).strip() if len(row) > 4 and row[4] else staff_id

                if MongoTeacher.objects(school_id=school_id, staff_id=staff_id).first():
                    skipped += 1
                    continue

                teacher = MongoTeacher(
                    school_id=school_id,
                    name=name,
                    staff_id=staff_id,
                    email=email,
                    department=department,
                    must_change_password=True,
                )
                teacher.set_password(temp_password)
                teacher.save()
                created += 1

            messages.success(
                request,
                f'Imported {created} teachers. Skipped {skipped} duplicates. '
                'Temporary password is column E if provided, otherwise the staff ID.'
            )
        except Exception as e:
            messages.error(request, f'Error reading Excel file: {e}')

    return redirect('teachers')


# ═══════════════════════════════════════════════════════════════════════
#  TIMETABLE VIEWS
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher', 'parent', 'student')
def timetable_view(request):
    """Display weekly timetable grid, filterable by class."""
    selected_class_id = request.GET.get('class', '')
    user_role = request.session.get('user_role', '')
    if user_role in ('parent', 'student'):
        from .utils import get_session_student
        session_student = get_session_student(request, create=True)
        if session_student and session_student.student_class_id:
            selected_class_id = str(session_student.student_class_id)

    classes = Class.objects.all()
    periods = Period.objects.all()

    entries = TimetableEntry.objects.select_related(
        'period', 'class_room', 'subject', 'teacher', 'original_teacher'
    )
    if selected_class_id:
        entries = entries.filter(class_room_id=selected_class_id)

    # Build grid: { (day, period_id): entry }
    grid = {}
    for entry in entries:
        grid[(entry.day, entry.period_id)] = entry

    days = TimetableEntry.DAY_CHOICES

    context = {
        'classes': classes,
        'periods': periods,
        'days': days,
        'grid': grid,
        'selected_class_id': int(selected_class_id) if selected_class_id else None,
    }
    return render(request, 'timetable.html', context)


@require_role('admin')
def timetable_edit(request):
    """Admin CRUD for timetable entries."""
    if request.method == 'POST':
        action = request.POST.get('action', 'add')
        day = int(request.POST.get('day', 0))
        period_id = int(request.POST.get('period_id', 0))
        class_id = int(request.POST.get('class_id', 0))
        subject_id = request.POST.get('subject_id', '')
        teacher_id = request.POST.get('teacher_id', '')

        if action == 'delete':
            TimetableEntry.objects.filter(
                day=day, period_id=period_id, class_room_id=class_id
            ).delete()
            messages.success(request, 'Timetable entry removed.')
        elif action in ('add', 'update'):
            if not subject_id or not teacher_id:
                messages.error(request, 'Subject and teacher are required.')
            else:
                TimetableEntry.objects.update_or_create(
                    day=day,
                    period_id=period_id,
                    class_room_id=class_id,
                    defaults={
                        'subject_id': int(subject_id),
                        'teacher_id': int(teacher_id),
                    }
                )
                messages.success(request, 'Timetable entry saved.')

        return redirect(f'/timetable/?class={class_id}')

    # GET: render the editor form
    classes = Class.objects.all()
    periods = Period.objects.all()
    subjects = Subject.objects.all()
    teachers = Teacher.objects.all()
    days = TimetableEntry.DAY_CHOICES

    context = {
        'classes': classes,
        'periods': periods,
        'subjects': subjects,
        'teachers': teachers,
        'days': days,
    }
    return render(request, 'timetable_edit.html', context)


@require_role('admin')
def substitute_teacher(request):
    """Quick teacher substitution for a specific day."""
    if request.method == 'POST':
        entry_id = request.POST.get('entry_id')
        new_teacher_id = request.POST.get('new_teacher_id')
        sub_date = request.POST.get('date', '')

        try:
            entry = TimetableEntry.objects.get(id=entry_id)
            new_teacher = Teacher.objects.get(id=new_teacher_id)

            # Save original teacher before overwriting
            entry.original_teacher = entry.teacher
            entry.teacher = new_teacher
            entry.is_substitution = True
            entry.substitution_date = sub_date or timezone.now().date()
            entry.save()

            # Notify
            notif_helpers.notify(
                'teacher',
                f'Substitution: {entry.subject.name}',
                f'You are substituting for {entry.original_teacher.name} — '
                f'{entry.subject.name} in {entry.class_room.name}, '
                f'Period {entry.period.number}.',
                category='system',
                school_id=request.session.get('school_id', ''),
            )
            notif_helpers.notify(
                'parent',
                f'Timetable Substitution: {entry.class_room.name}',
                f'{new_teacher.name} will handle {entry.subject.name}, Period {entry.period.number}.',
                category='system',
                action_url=f'/timetable/?class={entry.class_room_id}',
                school_id=request.session.get('school_id', ''),
            )

            messages.success(request, f'Substitution set: {new_teacher.name} replaces {entry.original_teacher.name}.')
        except (TimetableEntry.DoesNotExist, Teacher.DoesNotExist):
            messages.error(request, 'Invalid entry or teacher.')

    return redirect(request.META.get('HTTP_REFERER', '/timetable/'))


def live_period_api(request):
    """JSON API: Return current active period + timetable info.
    
    Response:
    {
        "active": true,
        "period": {"number": 4, "start": "10:15", "end": "11:00"},
        "entries": [
            {"class": "10-A", "subject": "Mathematics", "teacher": "Dr. Anita Kumar"}
        ]
    }
    """
    now_time = datetime.now().time()
    today_day = timezone.now().date().weekday()

    active_period = Period.objects.filter(
        start_time__lte=now_time, end_time__gte=now_time, is_break=False
    ).first()

    if not active_period:
        # Check if break
        break_period = Period.objects.filter(
            start_time__lte=now_time, end_time__gte=now_time, is_break=True
        ).first()
        if break_period:
            return JsonResponse({
                'active': False,
                'is_break': True,
                'label': break_period.label or 'Break',
                'end': break_period.end_time.strftime('%H:%M'),
            })
        return JsonResponse({'active': False, 'is_break': False})

    entries = TimetableEntry.objects.filter(
        day=today_day, period=active_period
    ).select_related('class_room', 'subject', 'teacher')

    return JsonResponse({
        'active': True,
        'period': {
            'number': active_period.number,
            'start': active_period.start_time.strftime('%H:%M'),
            'end': active_period.end_time.strftime('%H:%M'),
        },
        'entries': [
            {
                'class': e.class_room.name,
                'subject': e.subject.name,
                'teacher': e.teacher.name,
                'is_substitution': e.is_substitution,
            }
            for e in entries
        ]
    })



# ═══════════════════════════════════════════════════════════════════════
#  NOTIFICATION VIEWS
# ═══════════════════════════════════════════════════════════════════════

def notifications_view(request):
    """Full notification center — list with filtering."""
    category = request.GET.get('category', '')
    notifications = notif_helpers.get_notifications(request, limit=50, category=category or None)

    # Mark all as read action
    if request.method == 'POST' and request.POST.get('action') == 'mark_all_read':
        count = notif_helpers.mark_all_read(request)
        messages.success(request, f'Marked {count} notifications as read.')
        return redirect('notifications')

    categories = Notification.CATEGORY_CHOICES

    context = {
        'notifications': notifications,
        'categories': categories,
        'selected_category': category,
    }
    return render(request, 'notifications.html', context)


def notification_mark_read(request, notification_id):
    """Mark a single notification as read."""
    if request.method == 'POST':
        notif_helpers.mark_read(notification_id)
    return redirect(request.META.get('HTTP_REFERER', '/notifications/'))


def notifications_api(request):
    """JSON endpoint: unread notification count + latest 5.
    
    Used by the nav bell badge for real-time polling.
    Response: {"unread_count": 3, "latest": [...]}
    """
    count = notif_helpers.get_unread_count(request)
    latest = notif_helpers.get_notifications(request, limit=5)
    return JsonResponse({
        'unread_count': count,
        'latest': [
            {
                'id': n.id,
                'title': n.title,
                'message': n.message,
                'category': n.category,
                'is_read': n.is_read,
                'action_url': n.action_url,
                'created_at': n.created_at.isoformat() if n.created_at else '',
            }
            for n in latest
        ]
    })


# ═══════════════════════════════════════════════════════════════════════
#  PERIOD MANAGEMENT (Admin)
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin')
def manage_periods(request):
    """Admin: Create/update school period time slots."""
    if request.method == 'POST':
        action = request.POST.get('action', 'add')

        if action == 'add':
            number = int(request.POST.get('number', 1))
            start_time = request.POST.get('start_time', '')
            end_time = request.POST.get('end_time', '')
            is_break = request.POST.get('is_break') == 'on'
            label = request.POST.get('label', '')

            if start_time and end_time:
                Period.objects.update_or_create(
                    number=number,
                    defaults={
                        'start_time': start_time,
                        'end_time': end_time,
                        'is_break': is_break,
                        'label': label,
                    }
                )
                messages.success(request, f'Period {number} saved.')
            else:
                messages.error(request, 'Start and end time are required.')

        elif action == 'delete':
            period_id = request.POST.get('period_id')
            Period.objects.filter(id=period_id).delete()
            messages.success(request, 'Period deleted.')

        return redirect('manage_periods')

    periods = Period.objects.all()
    return render(request, 'manage_periods.html', {'periods': periods})


# ── AI Insights (Phase 4) ──────────────────────────────────────────────

@require_role('admin', 'teacher')
def ai_insights_view(request):
    from .ai_module import generate_all_insights
    insights = generate_all_insights()
    return render(request, 'ai_insights.html', {'insights': insights})


# ── Settings ──────────────────────────────────────────────────────────

@require_role('admin', 'teacher', 'student')
def settings_view(request):
    return render(request, 'settings.html', {})


# ── PWA Service Worker (served from root for full scope) ──────────────

def service_worker(request):
    from django.contrib.staticfiles import finders
    path = finders.find('sw.js')
    if not path:
        return HttpResponse('// sw not found', content_type='application/javascript', status=404)
    with open(path, 'r') as f:
        content = f.read()
    response = HttpResponse(content, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    response['Cache-Control'] = 'no-cache'
    return response


# ═══════════════════════════════════════════════════════════════════════
#  FEATURE 1 — PTMA Group Messages
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher', 'parent', 'student')
def group_chat_view(request, group_name):
    school_id = request.session.get('school_id', '')
    user_role = request.session.get('user_role', '')
    user_name = request.session.get('user_name', request.user.username if request.user.is_authenticated else 'User')

    if request.method == 'POST':
        content = request.POST.get('content', '').strip()
        if content:
            GroupMessage.objects.create(
                group_name=group_name,
                group_type='ptma' if group_name == 'PTMA' else 'class',
                school_id=school_id,
                sender_name=user_name,
                sender_role=user_role,
                content=content,
            )
        return redirect('group_chat', group_name=group_name)

    msgs = GroupMessage.objects.filter(group_name=group_name, school_id=school_id)
    return render(request, 'group_chat.html', {
        'group_name': group_name,
        'msgs': msgs,
        'user_name': user_name,
        'user_role': user_role,
        'is_ptma': group_name == 'PTMA',
    })


@require_role('admin', 'teacher')
def schedule_ptma_meeting(request):
    if request.method == 'POST':
        school_id = request.session.get('school_id', '')
        meeting_date = request.POST.get('meeting_date', '')
        meeting_note = request.POST.get('meeting_note', 'PTMA Meeting scheduled.')
        title = f"PTMA Meeting Scheduled{': ' + meeting_date if meeting_date else ''}"
        # Notify all parents in this school
        Notification.objects.create(
            recipient_role='parent',
            school_id=school_id,
            title=title,
            message=meeting_note,
            category='general',
            action_url='/comms/group/PTMA/',
        )
        messages.success(request, 'Meeting notification sent to all parents.')
    return redirect('group_chat', group_name='PTMA')


# ═══════════════════════════════════════════════════════════════════════
#  FEATURE 2 — Daily Log
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher')
def daily_log_view(request):
    teacher_id = str(request.session.get('staff_id', ''))
    user_name = request.session.get('user_name', request.user.username if request.user.is_authenticated else '')
    today = date.today()
    classes = Class.objects.all()

    filter_date_str = request.GET.get('date', str(today))
    filter_class = request.GET.get('class', '')
    try:
        filter_date = date.fromisoformat(filter_date_str)
    except ValueError:
        filter_date = today

    if request.method == 'POST':
        action = request.POST.get('action', 'create')
        if action == 'edit':
            log_id = request.POST.get('log_id')
            log = get_object_or_404(DailyLog, id=log_id)
            log.subject = request.POST.get('subject', log.subject)
            log.period_number = int(request.POST.get('period_number', log.period_number))
            log.topic_covered = request.POST.get('topic_covered', log.topic_covered)
            log.homework = request.POST.get('homework', '')
            log.notes = request.POST.get('notes', '')
            log.save()
            messages.success(request, 'Log updated.')
        else:
            class_id = request.POST.get('student_class')
            student_class = Class.objects.filter(id=class_id).first() if class_id else None
            DailyLog.objects.create(
                teacher_name=user_name,
                teacher_id=teacher_id,
                student_class=student_class,
                subject=request.POST.get('subject', ''),
                log_date=request.POST.get('log_date', today),
                period_number=int(request.POST.get('period_number', 1)),
                topic_covered=request.POST.get('topic_covered', ''),
                homework=request.POST.get('homework', ''),
                notes=request.POST.get('notes', ''),
            )
            messages.success(request, 'Log entry added.')
        return redirect('daily_log')

    logs_qs = DailyLog.objects.filter(log_date=filter_date)
    user_role = request.session.get('user_role', '')
    if user_role == 'teacher' and teacher_id:
        logs_qs = logs_qs.filter(teacher_id=teacher_id)
    if filter_class:
        logs_qs = logs_qs.filter(student_class_id=filter_class)

    return render(request, 'daily_log.html', {
        'logs': logs_qs,
        'classes': classes,
        'today': today,
        'filter_date': filter_date,
        'filter_class': filter_class,
    })


# ═══════════════════════════════════════════════════════════════════════
#  FEATURE 3 — Materials Panel
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher', 'parent', 'student')
def materials_view(request):
    from .utils import generate_unique_filename
    school_id = request.session.get('school_id', '')
    user_role = request.session.get('user_role', '')
    is_teacher = user_role in ('teacher', 'admin')
    classes = Class.objects.all()
    selected_class = request.GET.get('class', '')

    if request.method == 'POST' and is_teacher:
        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '')
        subject = request.POST.get('subject', '')
        class_id = request.POST.get('student_class', '')
        uploaded_file = request.FILES.get('file')
        if title and uploaded_file:
            ext = uploaded_file.name.rsplit('.', 1)[-1].lower() if '.' in uploaded_file.name else ''
            if ext == 'pdf':
                file_type = 'pdf'
            elif ext in ('jpg', 'jpeg', 'png', 'gif', 'webp'):
                file_type = 'image'
            elif ext in ('doc', 'docx'):
                file_type = 'doc'
            else:
                file_type = 'other'
            uploaded_file.name = generate_unique_filename(uploaded_file.name, prefix='material')
            student_class = Class.objects.filter(id=class_id).first() if class_id else None
            Material.objects.create(
                title=title,
                description=description,
                file=uploaded_file,
                file_type=file_type,
                student_class=student_class,
                subject=subject,
                uploaded_by=request.session.get('user_name', ''),
                school_id=school_id,
            )
            messages.success(request, 'Material uploaded.')
        return redirect('materials')

    mats = Material.objects.filter(school_id=school_id)
    if not is_teacher:
        # parents/students: restrict to their class
        admission_no = request.session.get('admission_number', '')
        student = Student.objects.filter(admission_number=admission_no).first()
        if student and student.student_class:
            mats = mats.filter(student_class=student.student_class)
        else:
            mats = mats.none()
    if selected_class:
        mats = mats.filter(student_class_id=selected_class)

    return render(request, 'materials.html', {
        'materials': mats,
        'classes': classes,
        'selected_class': selected_class,
        'is_teacher': is_teacher,
    })


@require_role('admin', 'teacher')
def material_delete(request, pk):
    mat = get_object_or_404(Material, pk=pk)
    mat.file.delete(save=False)
    mat.delete()
    messages.success(request, 'Material deleted.')
    return redirect('materials')


# ═══════════════════════════════════════════════════════════════════════
#  FEATURE 4 — AI Chat Board
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher')
def ai_chat_view(request):
    if request.method == 'POST':
        from .ai_module import generate_all_insights
        try:
            body = json.loads(request.body)
            msg = body.get('message', '').lower().strip()
        except Exception:
            msg = request.POST.get('message', '').lower().strip()

        insights = generate_all_insights()
        att = insights.get('attendance', {})
        perf = insights.get('performance', {})
        at_risk = att.get('at_risk', [])

        if 'attendance' in msg:
            rate = att.get('overall_pct', 'N/A')
            reply = f"Overall attendance rate (last 30 days): {rate}%."
            class_stats = att.get('class_stats', [])
            if class_stats:
                lines = [f"  • {c['class_name']}: {c['pct']}%" for c in class_stats[:5]]
                reply += "\n\nBy class:\n" + "\n".join(lines)
        elif any(k in msg for k in ('mark', 'performance', 'score', 'grade')):
            top = perf.get('top_students', [])
            bottom = perf.get('bottom_students', [])
            reply = "Performance overview:\n"
            if top:
                reply += "Top students: " + ", ".join(s['name'] for s in top[:3]) + ".\n"
            if bottom:
                reply += "Needs attention: " + ", ".join(s['name'] for s in bottom[:3]) + "."
            if not top and not bottom:
                reply = "No marks data available yet."
        elif 'at risk' in msg or 'atrisk' in msg or 'risk' in msg:
            if at_risk:
                names = ", ".join(s['name'] for s in at_risk[:5])
                reply = f"At-risk students (low attendance): {names}."
            else:
                reply = "No at-risk students identified. Attendance looks good!"
        elif 'assignment' in msg or 'homework' in msg:
            asgn_data = insights.get('assignments', {})
            total = asgn_data.get('total', 0)
            overdue = asgn_data.get('overdue', 0)
            reply = f"Total assignments: {total}. Overdue: {overdue}."
        elif 'today' in msg or 'summary' in msg:
            from .models import Class as ClassModel
            class_count = ClassModel.objects.count()
            today_str = date.today().strftime('%d %B %Y')
            reply = f"Today is {today_str}. There are {class_count} classes in the school."
        else:
            reply = (
                "I can answer questions about attendance, student performance, "
                "at-risk students, assignments, and today's summary. Try asking one of those!"
            )
        return JsonResponse({'reply': reply})

    return render(request, 'ai_chat.html')


@require_role('admin', 'teacher', 'parent', 'student')
def performance_predictor_view(request):
    from .utils import get_session_student
    user_role = request.session.get('user_role', '')
    student = get_session_student(request, create=True) if user_role in ('parent', 'student') else None
    students = Student.objects.filter(status='active').select_related('student_class')
    if student:
        students = students.filter(id=student.id)

    rows = []
    for s in students[:30]:
        marks = Mark.objects.filter(student=s)
        att_total = Attendance.objects.filter(student=s).count()
        att_present = Attendance.objects.filter(student=s, status='present').count()
        attendance_pct = round(att_present / att_total * 100) if att_total else 92
        avg = 0
        if marks.exists():
            total = 0
            count = 0
            for m in marks:
                if m.total_marks:
                    total += float(m.marks_obtained) / float(m.total_marks) * 100
                    count += 1
            avg = round(total / count) if count else 0
        else:
            avg = 84
        predicted = min(100, max(0, round((avg * 0.68) + (attendance_pct * 0.24) + 6)))
        risk = 'Low'
        if predicted < 60 or attendance_pct < 75:
            risk = 'High'
        elif predicted < 75:
            risk = 'Medium'
        rows.append({
            'student': s,
            'attendance': attendance_pct,
            'avg': avg,
            'predicted': predicted,
            'risk': risk,
            'note': 'Strong trend' if risk == 'Low' else ('Needs steady support' if risk == 'Medium' else 'Teacher callback recommended'),
        })

    overall = round(sum(r['predicted'] for r in rows) / len(rows)) if rows else 0
    return render(request, 'performance_predictor.html', {
        'rows': rows,
        'overall': overall,
        'is_parent': user_role in ('parent', 'student'),
    })


@require_role('admin', 'teacher', 'parent', 'student')
def callback_tickets_view(request):
    from .utils import get_session_student
    user_role = request.session.get('user_role', '')
    student = get_session_student(request, create=True) if user_role in ('parent', 'student') else None
    if request.method == 'POST':
        action = request.POST.get('action', 'create')
        if action == 'create' and student:
            CallbackTicket.objects.create(
                student=student,
                parent_name=request.session.get('user_name', student.guardian_name or 'Parent'),
                teacher=student.student_class.class_teacher if student.student_class else None,
                topic=request.POST.get('topic', 'Academic discussion'),
                preferred_slot=request.POST.get('preferred_slot', ''),
                message=request.POST.get('message', ''),
            )
            notif_helpers.notify('teacher', 'Parent Callback Requested', f'{student.name} parent requested a callback.', category='general', action_url='/callback-tickets/', school_id=request.session.get('school_id', ''))
            messages.success(request, 'Callback ticket created.')
        elif action == 'update' and user_role in ('admin', 'teacher'):
            ticket = get_object_or_404(CallbackTicket, id=request.POST.get('ticket_id'))
            ticket.status = request.POST.get('status', ticket.status)
            ticket.teacher_note = request.POST.get('teacher_note', ticket.teacher_note)
            ticket.save()
            messages.success(request, 'Callback ticket updated.')
        return redirect('callback_tickets')

    tickets = CallbackTicket.objects.select_related('student', 'teacher', 'student__student_class')
    if student:
        tickets = tickets.filter(student=student)
    elif user_role == 'teacher':
        teacher_name = request.session.get('user_name', '')
        teacher = Teacher.objects.filter(name__iexact=teacher_name).first()
        if teacher:
            tickets = tickets.filter(Q(teacher=teacher) | Q(teacher__isnull=True))
    return render(request, 'callback_tickets.html', {'tickets': tickets, 'is_parent': bool(student)})


@require_role('admin', 'teacher', 'parent', 'student')
def exam_applications_view(request):
    from .utils import get_session_student
    user_role = request.session.get('user_role', '')
    student = get_session_student(request, create=True) if user_role in ('parent', 'student') else None
    if request.method == 'POST':
        action = request.POST.get('action', 'create')
        if action == 'create' and student:
            avg = 84
            marks = Mark.objects.filter(student=student)
            if marks.exists():
                vals = [float(m.marks_obtained) / float(m.total_marks) * 100 for m in marks if m.total_marks]
                avg = round(sum(vals) / len(vals)) if vals else avg
            note = 'Eligible. Keep revision consistent.' if avg >= 60 else 'Needs teacher review before exam application.'
            ExamApplication.objects.create(
                student=student,
                exam_name=request.POST.get('exam_name', 'Unit Exam'),
                subject=request.POST.get('subject', ''),
                reason=request.POST.get('reason', ''),
                performance_note=note,
            )
            notif_helpers.notify('teacher', 'Exam Application Submitted', f'{student.name} submitted an exam application.', category='academic', action_url='/exam-applications/', school_id=request.session.get('school_id', ''))
            messages.success(request, 'Exam application submitted.')
        elif action == 'review' and user_role in ('admin', 'teacher'):
            app = get_object_or_404(ExamApplication, id=request.POST.get('application_id'))
            app.status = request.POST.get('status', app.status)
            app.reviewer_note = request.POST.get('reviewer_note', app.reviewer_note)
            app.save()
            messages.success(request, 'Exam application updated.')
        return redirect('exam_applications')

    apps = ExamApplication.objects.select_related('student', 'student__student_class')
    if student:
        apps = apps.filter(student=student)
    return render(request, 'exam_applications.html', {'applications': apps, 'is_parent': bool(student)})


@require_role('admin', 'teacher', 'parent', 'student')
def student_leave_view(request):
    from .utils import get_session_student
    user_role = request.session.get('user_role', '')
    student = get_session_student(request, create=True) if user_role in ('parent', 'student') else None
    today = date.today()
    if request.method == 'POST':
        action = request.POST.get('action', 'create')
        if action == 'create' and student:
            month_start = today.replace(day=1)
            month_count = StudentLeaveRequest.objects.filter(
                student=student,
                created_at__date__gte=month_start,
                status__in=['pending', 'approved'],
            ).count()
            if month_count >= 3:
                messages.warning(request, 'You have already requested 3 leaves this month. Please contact the class teacher.')
            else:
                StudentLeaveRequest.objects.create(
                    student=student,
                    from_date=request.POST.get('from_date') or today,
                    to_date=request.POST.get('to_date') or today,
                    reason=request.POST.get('reason', ''),
                )
                notif_helpers.notify('teacher', 'Student Leave Request', f'{student.name} submitted a leave request.', category='attendance', action_url='/student-leaves/', school_id=request.session.get('school_id', ''))
                messages.success(request, 'Leave request submitted.')
        elif action == 'review' and user_role in ('admin', 'teacher'):
            req = get_object_or_404(StudentLeaveRequest, id=request.POST.get('leave_id'))
            req.status = request.POST.get('status', req.status)
            req.teacher_note = request.POST.get('teacher_note', req.teacher_note)
            req.save()
            notif_helpers.notify('parent', f'Leave {req.get_status_display()}', f'{req.student.name} leave request was {req.get_status_display().lower()}.', category='attendance', action_url='/student-leaves/', school_id=request.session.get('school_id', ''))
            messages.success(request, 'Student leave updated.')
        return redirect('student_leave')

    leaves = StudentLeaveRequest.objects.select_related('student', 'student__student_class')
    if student:
        leaves = leaves.filter(student=student)
    monthly_used = 0
    if student:
        monthly_used = StudentLeaveRequest.objects.filter(student=student, created_at__date__gte=today.replace(day=1), status__in=['pending', 'approved']).count()
    return render(request, 'student_leave.html', {
        'leaves': leaves,
        'is_parent': bool(student),
        'monthly_used': monthly_used,
        'monthly_limit': 3,
        'today': today,
    })


# ═══════════════════════════════════════════════════════════════════════
#  FEATURE 5 — Health Card
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher', 'parent', 'student')
def health_card_view(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    user_role = request.session.get('user_role', '')
    is_teacher = user_role in ('teacher', 'admin')

    if request.method == 'POST' and is_teacher:
        HealthRecord.objects.create(
            student=student,
            record_type=request.POST.get('record_type', 'note'),
            title=request.POST.get('title', ''),
            description=request.POST.get('description', ''),
            severity=request.POST.get('severity', 'low'),
            recorded_by=request.session.get('user_name', ''),
        )
        messages.success(request, 'Health record added.')
        return redirect('health_card', student_id=student_id)

    records = HealthRecord.objects.filter(student=student)
    allergy_count = records.filter(record_type='allergy').count()
    condition_count = records.filter(record_type='condition').count()
    incident_count = records.filter(record_type='incident').count()

    return render(request, 'health_card.html', {
        'student': student,
        'records': records,
        'is_teacher': is_teacher,
        'allergy_count': allergy_count,
        'condition_count': condition_count,
        'incident_count': incident_count,
    })


# ═══════════════════════════════════════════════════════════════════════
#  FEATURE 6 — Leave Requests
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher')
def leave_request_view(request):
    user_role = request.session.get('user_role', '')
    teacher_id = str(request.session.get('staff_id', ''))
    teacher_name = request.session.get('user_name', '')
    today = date.today()
    status_filter = request.GET.get('status', '')

    if request.method == 'POST' and user_role == 'teacher':
        from_date_str = request.POST.get('from_date', '')
        to_date_str = request.POST.get('to_date', '')
        # Monthly limit check
        month_start = today.replace(day=1)
        month_count = LeaveRequest.objects.filter(
            teacher_id=teacher_id,
            created_at__date__gte=month_start,
            status__in=['pending', 'approved'],
        ).count()
        if month_count >= 3:
            messages.warning(request, 'You have used 3 leaves this month. Contact admin for additional leaves.')
        else:
            LeaveRequest.objects.create(
                teacher_name=teacher_name,
                teacher_id=teacher_id,
                leave_type=request.POST.get('leave_type', 'personal'),
                from_date=from_date_str,
                to_date=to_date_str,
                reason=request.POST.get('reason', ''),
            )
            messages.success(request, 'Leave request submitted.')
        return redirect('leave_request')

    if user_role == 'admin':
        leaves = LeaveRequest.objects.all()
    else:
        leaves = LeaveRequest.objects.filter(teacher_id=teacher_id)

    if status_filter:
        leaves = leaves.filter(status=status_filter)

    # Monthly usage for teachers
    month_start = today.replace(day=1)
    monthly_used = 0
    if user_role == 'teacher' and teacher_id:
        monthly_used = LeaveRequest.objects.filter(
            teacher_id=teacher_id,
            created_at__date__gte=month_start,
            status__in=['pending', 'approved'],
        ).count()

    return render(request, 'leave_request.html', {
        'leaves': leaves,
        'is_admin': user_role == 'admin',
        'status_filter': status_filter,
        'monthly_used': monthly_used,
        'monthly_limit': 3,
        'today': today,
    })


@require_role('admin')
def leave_approve_view(request, pk):
    leave = get_object_or_404(LeaveRequest, pk=pk)
    if request.method == 'POST':
        action = request.POST.get('action', '')
        leave.admin_note = request.POST.get('admin_note', '')
        if action == 'approve':
            leave.status = 'approved'
            messages.success(request, 'Leave approved.')
        elif action == 'deny':
            leave.status = 'denied'
            messages.success(request, 'Leave denied.')
        leave.save()
        return redirect('leave_request')

    return render(request, 'leave_approve.html', {'leave': leave})


@require_role('admin', 'teacher')
def teacher_dashboard(request):
    """
    Renders the new Teacher Dashboard replica.
    """
    return render(request, 'teacher_dashboard_new.html')

@require_role('admin', 'teacher')
def teacher_class_detail(request):
    """
    Renders the new Teacher Class Detail replica.
    """
    return render(request, 'teacher_class_detail_new.html')
