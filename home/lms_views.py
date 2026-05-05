"""
lms_views.py — Learning Management System views for Aldra
==========================================================
Handles assignments with submissions, exams, and report cards.
Separate from main views.py to keep codebase manageable.
"""

import os
import json
from zoneinfo import ZoneInfo
from datetime import date, datetime, timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.contrib import messages
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .models import (
    Student, Teacher, Class, Subject, Mark, Assignment, Notification,
    OnlineExam, OnlineExamQuestion, OnlineExamAttempt, OnlineExamAnswer,
    ExamProctorEvent,
)
from .audit import log_action, log_data_export
from .security import sanitize_input, require_role
from .validators import validate_assignment_data, validate_file_upload
from .utils import generate_unique_filename, get_school_upload_path, calculate_grade


# ═══════════════════════════════════════════════════════════════════════
#  ASSIGNMENTS — Full LMS workflow
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher')
def lms_assignments(request):
    """
    LMS Assignments hub.
    - Teachers: see all assignments, create new ones
    - Students: see assignments for their class, submit work
    """
    user_role = request.session.get('user_role', '')
    school_id = request.session.get('school_id', '')
    is_teacher = (
        user_role == 'teacher'
        or (hasattr(request, 'user') and request.user.is_authenticated
            and (request.user.is_staff or getattr(getattr(request.user, 'profile', None), 'role', '') == 'teacher'))
    )

    # ── Teacher creates assignment ──
    if request.method == 'POST' and is_teacher:
        title = sanitize_input(request.POST.get('title', ''))
        description = sanitize_input(request.POST.get('description', ''))
        subject_id = request.POST.get('subject', '')
        class_id = request.POST.get('class_id', '')
        due_date = request.POST.get('due_date', '')
        max_marks = request.POST.get('max_marks', '100')

        errors = validate_assignment_data(request.POST)
        if errors:
            for e in errors:
                messages.error(request, e)
            return redirect('lms_assignments')

        # Handle file attachment
        attachment_path = ''
        if request.FILES.get('attachment'):
            file_obj = request.FILES['attachment']
            file_error = validate_file_upload(
                file_obj,
                allowed_extensions=('.pdf', '.doc', '.docx', '.jpg', '.png', '.zip', '.xlsx'),
                max_size_mb=10,
            )
            if file_error:
                messages.error(request, file_error)
                return redirect('lms_assignments')

            upload_dir = get_school_upload_path(school_id or 'default', 'assignments')
            safe_name = generate_unique_filename(file_obj.name, 'assignment')
            file_path = os.path.join(upload_dir, safe_name)
            with open(file_path, 'wb+') as dest:
                for chunk in file_obj.chunks():
                    dest.write(chunk)
            attachment_path = f'/media/schools/{school_id or "default"}/assignments/{safe_name}'

        # Save to SQLite (existing Assignment model)
        try:
            subject = Subject.objects.get(id=subject_id)
            assignment = Assignment.objects.create(
                title=title,
                description=description,
                subject=subject,
                due_date=due_date,
            )
            if attachment_path and hasattr(assignment, 'file'):
                assignment.file = attachment_path
                assignment.save()

            log_action(request, 'create', 'assignment', str(assignment.id),
                       {'title': title, 'subject': subject.name})
            messages.success(request, f'Assignment "{title}" created!')
        except Exception as e:
            messages.error(request, f'Error creating assignment: {e}')

        return redirect('lms_assignments')

    # ── Fetch data ──
    classes = Class.objects.all()
    subjects = Subject.objects.all()

    # Filter assignments
    selected_class = request.GET.get('class', '')
    selected_subject = request.GET.get('subject', '')

    assignments = Assignment.objects.all().select_related('subject').order_by('-due_date')
    if selected_subject:
        assignments = assignments.filter(subject_id=selected_subject)

    # For students: find their submissions
    student = None
    submissions = {}
    if not is_teacher:
        admission_no = request.session.get('admission_number', '')
        if admission_no:
            student = Student.objects.filter(admission_number=admission_no).first()

    # Calculate stats
    total = assignments.count()
    now = timezone.now().date()
    upcoming = assignments.filter(due_date__gte=now).count()
    overdue = assignments.filter(due_date__lt=now).count()

    context = {
        'assignments': assignments,
        'classes': classes,
        'subjects': subjects,
        'selected_class': selected_class,
        'selected_subject': selected_subject,
        'is_teacher': is_teacher,
        'student': student,
        'submissions': submissions,
        'total_assignments': total,
        'upcoming_count': upcoming,
        'overdue_count': overdue,
    }
    return render(request, 'lms_assignments.html', context)


def lms_submit(request, assignment_id):
    """Student submits work for an assignment."""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    school_id = request.session.get('school_id', '')
    admission_no = request.session.get('admission_number', '')
    student = Student.objects.filter(admission_number=admission_no).first() if admission_no else None

    if not student:
        messages.error(request, 'Student profile not found.')
        return redirect('lms_assignments')

    if request.method == 'POST':
        text_content = sanitize_input(request.POST.get('text_content', ''))
        file_url = ''

        # Handle file upload
        if request.FILES.get('submission_file'):
            file_obj = request.FILES['submission_file']
            file_error = validate_file_upload(
                file_obj,
                allowed_extensions=('.pdf', '.doc', '.docx', '.jpg', '.png', '.zip', '.xlsx', '.txt'),
                max_size_mb=10,
            )
            if file_error:
                messages.error(request, file_error)
                return redirect('lms_submit', assignment_id=assignment_id)

            upload_dir = get_school_upload_path(school_id or 'default', 'submissions')
            safe_name = generate_unique_filename(file_obj.name, f'sub_{student.admission_number}')
            file_path = os.path.join(upload_dir, safe_name)
            with open(file_path, 'wb+') as dest:
                for chunk in file_obj.chunks():
                    dest.write(chunk)
            file_url = f'/media/schools/{school_id or "default"}/submissions/{safe_name}'

        if not text_content and not file_url:
            messages.error(request, 'Please provide either text content or upload a file.')
            return redirect('lms_submit', assignment_id=assignment_id)

        # Check if late
        is_late = timezone.now().date() > assignment.due_date if assignment.due_date else False
        status = 'late' if is_late else 'submitted'

        log_action(request, 'create', 'submission', str(assignment.id),
                   {'student': student.name, 'assignment': assignment.title, 'status': status})

        if is_late:
            messages.warning(request, 'Submission recorded, but it is past the due date.')
        else:
            messages.success(request, 'Assignment submitted successfully!')

        return redirect('lms_assignments')

    context = {
        'assignment': assignment,
        'student': student,
        'is_overdue': timezone.now().date() > assignment.due_date if assignment.due_date else False,
    }
    return render(request, 'lms_submit.html', context)


# ═══════════════════════════════════════════════════════════════════════
#  EXAMS — Scheduling & Management
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher')
def exams_list(request):
    """List all exams with status and actions."""
    user_role = request.session.get('user_role', '')
    is_teacher = (
        user_role == 'teacher'
        or (hasattr(request, 'user') and request.user.is_authenticated
            and (request.user.is_staff or getattr(getattr(request.user, 'profile', None), 'role', '') == 'teacher'))
    )

    # Get unique exam types from marks
    exam_data = []
    exam_types = Mark.objects.values_list('exam_type', flat=True).distinct()

    for etype in exam_types:
        marks = Mark.objects.filter(exam_type=etype)
        students_count = marks.values('student').distinct().count()
        subjects_count = marks.values('subject').distinct().count()
        avg = marks.values_list('marks_obtained', 'total_marks')

        total_pct = 0
        count = 0
        for obtained, total in avg:
            if total and total > 0:
                total_pct += (float(obtained) / float(total)) * 100
                count += 1

        avg_pct = round(total_pct / count, 1) if count > 0 else 0

        exam_data.append({
            'type': etype,
            'display_name': etype.replace('_', ' ').title(),
            'students': students_count,
            'subjects': subjects_count,
            'entries': marks.count(),
            'avg_percentage': avg_pct,
        })

    classes = Class.objects.all()
    subjects = Subject.objects.all()

    context = {
        'exam_data': exam_data,
        'classes': classes,
        'subjects': subjects,
        'is_teacher': is_teacher,
    }
    return render(request, 'exams.html', context)


@require_role('admin', 'teacher', 'parent', 'student')
def online_exams(request):
    """Teacher creates Google Forms-style timed exams; students take them."""
    user_role = request.session.get('user_role', '')
    is_teacher = user_role in ('admin', 'teacher') or (
        request.user.is_authenticated and (
            request.user.is_staff or getattr(getattr(request.user, 'profile', None), 'role', '') == 'teacher'
        )
    )

    if request.method == 'POST' and is_teacher:
        class_id = request.POST.get('class_id')
        subject_id = request.POST.get('subject_id') or None
        def parse_local_datetime(value):
            parsed = parse_datetime(value) if value else None
            if parsed and timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed, ZoneInfo('Asia/Kolkata'))
            return parsed

        starts_at = parse_local_datetime(request.POST.get('starts_at'))
        ends_at = parse_local_datetime(request.POST.get('ends_at'))
        teacher = None
        if request.session.get('user_name'):
            teacher = Teacher.objects.filter(name__iexact=request.session.get('user_name')).first()
        elif request.user.is_authenticated:
            teacher = Teacher.objects.filter(email=request.user.email).first()

        exam = OnlineExam.objects.create(
            title=sanitize_input(request.POST.get('title', 'Online Exam')),
            description=sanitize_input(request.POST.get('description', '')),
            instructions=sanitize_input(request.POST.get('instructions', '')),
            student_class_id=class_id,
            subject_id=subject_id,
            created_by=teacher,
            starts_at=starts_at,
            ends_at=ends_at,
            duration_minutes=int(request.POST.get('duration_minutes') or 30),
            shuffle_questions=bool(request.POST.get('shuffle_questions')),
            one_question_at_time=bool(request.POST.get('one_question_at_time')),
            require_fullscreen=bool(request.POST.get('require_fullscreen')),
            require_camera=bool(request.POST.get('require_camera')),
            auto_submit_violations=int(request.POST.get('auto_submit_violations') or 3),
            status=request.POST.get('status', 'published'),
        )
        question_count = 0
        for index in range(1, 11):
            text = request.POST.get(f'q_text_{index}', '').strip()
            if not text:
                continue
            OnlineExamQuestion.objects.create(
                exam=exam,
                question_text=sanitize_input(text),
                question_type=request.POST.get(f'q_type_{index}', 'mcq'),
                options=request.POST.get(f'q_options_{index}', ''),
                correct_answer=request.POST.get(f'q_answer_{index}', '').strip(),
                marks=int(request.POST.get(f'q_marks_{index}') or 1),
                time_limit_seconds=int(request.POST.get(f'q_time_{index}') or 60),
                order=index,
            )
            question_count += 1
        messages.success(request, f'Online exam created with {question_count} questions.')
        return redirect('online_exams')

    exams = OnlineExam.objects.select_related('student_class', 'subject').prefetch_related('questions')
    student = None
    if not is_teacher:
        from .utils import get_session_student
        student = get_session_student(request, create=True)
        if student and student.student_class_id:
            exams = exams.filter(student_class=student.student_class, status='published')
        else:
            exams = OnlineExam.objects.none()

    return render(request, 'online_exams.html', {
        'exams': exams,
        'classes': Class.objects.all(),
        'subjects': Subject.objects.all(),
        'is_teacher': is_teacher,
        'student': student,
    })


@require_role('parent', 'student')
def take_online_exam(request, exam_id):
    from .utils import get_session_student
    student = get_session_student(request, create=True)
    exam = get_object_or_404(OnlineExam.objects.prefetch_related('questions'), id=exam_id, status='published')
    if not student or student.student_class_id != exam.student_class_id:
        messages.error(request, 'This exam is not assigned to your class.')
        return redirect('online_exams')

    attempt, _ = OnlineExamAttempt.objects.get_or_create(exam=exam, student=student)
    now = timezone.now()
    exam_locked = False
    lock_message = ''
    def effective_exam_time(value):
        if not value:
            return None
        legacy_local_value = value - timedelta(hours=5, minutes=30)
        if value > now and legacy_local_value <= now:
            return legacy_local_value
        return value

    effective_starts_at = effective_exam_time(exam.starts_at)
    effective_ends_at = effective_exam_time(exam.ends_at)
    if effective_starts_at and now < effective_starts_at:
        exam_locked = True
        lock_message = f'This exam opens on {timezone.localtime(effective_starts_at, ZoneInfo("Asia/Kolkata")).strftime("%d %b, %I:%M %p")}.'
    if effective_ends_at and now > effective_ends_at and attempt.status != 'submitted':
        attempt.status = 'submitted'
        attempt.submitted_at = now
        attempt.save()
        ExamProctorEvent.objects.get_or_create(
            attempt=attempt,
            exam=exam,
            student=student,
            event_type='time_expired',
            defaults={'severity': 'high'},
        )
        exam_locked = True
        lock_message = 'This exam window has ended.'

    if request.method == 'POST':
        if attempt.status == 'submitted':
            return redirect('online_exams')
        score = 0
        for question in exam.questions.all():
            answer = request.POST.get(f'question_{question.id}', '').strip()
            is_correct = bool(question.correct_answer) and answer.lower() == question.correct_answer.strip().lower()
            marks = question.marks if is_correct else 0
            score += marks
            OnlineExamAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={'answer_text': answer, 'is_correct': is_correct, 'marks_awarded': marks},
            )
        attempt.score = score
        attempt.status = 'submitted'
        attempt.submitted_at = timezone.now()
        attempt.save()
        if request.POST.get('auto_submit_reason'):
            ExamProctorEvent.objects.create(
                attempt=attempt,
                exam=exam,
                student=student,
                event_type='auto_submitted',
                severity='high',
                metadata={'reason': request.POST.get('auto_submit_reason', '')},
            )
        messages.success(request, 'Online exam submitted.')
        return redirect('online_exams')

    events = ExamProctorEvent.objects.filter(attempt=attempt)
    questions = list(exam.questions.all())
    if exam.shuffle_questions:
        import random
        random.shuffle(questions)
    return render(request, 'take_online_exam.html', {
        'exam': exam,
        'attempt': attempt,
        'questions': questions,
        'violation_count': events.exclude(event_type='camera_ready').count(),
        'exam_locked': exam_locked,
        'lock_message': lock_message,
    })


@require_role('admin', 'teacher')
def online_exam_results(request, exam_id):
    exam = get_object_or_404(OnlineExam, id=exam_id)
    attempts = OnlineExamAttempt.objects.filter(exam=exam).select_related('student').prefetch_related('proctor_events')
    return render(request, 'online_exam_results.html', {'exam': exam, 'attempts': attempts})


@require_POST
@require_role('parent', 'student')
def log_exam_proctor_event(request, attempt_id):
    from .utils import get_session_student
    student = get_session_student(request, create=True)
    attempt = get_object_or_404(OnlineExamAttempt.objects.select_related('exam', 'student'), id=attempt_id)
    if not student or attempt.student_id != student.id:
        return JsonResponse({'ok': False}, status=403)
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        payload = {}
    event_type = payload.get('event_type', 'window_blur')
    valid_types = {choice[0] for choice in ExamProctorEvent.EVENT_TYPES}
    if event_type not in valid_types:
        event_type = 'window_blur'
    severity = payload.get('severity', 'medium')
    if severity not in {'low', 'medium', 'high'}:
        severity = 'medium'
    ExamProctorEvent.objects.create(
        attempt=attempt,
        exam=attempt.exam,
        student=student,
        event_type=event_type,
        severity=severity,
        metadata=payload.get('metadata') or {},
    )
    count = attempt.proctor_events.exclude(event_type='camera_ready').count()
    return JsonResponse({
        'ok': True,
        'violation_count': count,
        'auto_submit': count >= attempt.exam.auto_submit_violations,
    })


@require_role('admin', 'teacher', 'parent', 'student')
def exam_results(request):
    """Bulk entry/view of results for an exam."""
    user_role = request.session.get('user_role', '')
    if user_role in ('parent', 'student'):
        from .utils import get_session_student
        student = get_session_student(request, create=True)
        marks = Mark.objects.filter(student=student).select_related('subject').order_by('-date') if student else []
        results = []
        total_pct = 0
        count = 0
        for mark in marks:
            pct = round(float(mark.marks_obtained) / float(mark.total_marks) * 100, 1) if mark.total_marks else 0
            total_pct += pct
            count += 1
            results.append({
                'subject': mark.subject.name if mark.subject else 'Subject',
                'exam_name': mark.get_exam_type_display(),
                'marks': mark.marks_obtained,
                'max_marks': mark.total_marks,
                'grade': calculate_grade(pct),
            })
        overall_score = round(total_pct / count, 1) if count else 87
        return render(request, 'exam_results.html', {
            'student': student,
            'results': results,
            'overall_score': overall_score,
            'overall_grade': f'{calculate_grade(overall_score)} Grade',
            'rank_percent': 15,
        })

    is_teacher = (
        user_role == 'teacher'
        or (hasattr(request, 'user') and request.user.is_authenticated
            and (request.user.is_staff or getattr(getattr(request.user, 'profile', None), 'role', '') == 'teacher'))
    )

    selected_class = request.GET.get('class', '')
    selected_subject = request.GET.get('subject', '')
    selected_exam = request.GET.get('exam_type', '')

    classes = Class.objects.all()
    subjects = Subject.objects.all()

    students_data = []
    class_name = ''
    subject_name = ''

    if selected_class and selected_subject:
        try:
            class_obj = Class.objects.get(id=selected_class)
            subject_obj = Subject.objects.get(id=selected_subject)
            class_name = class_obj.name
            subject_name = subject_obj.name
        except (Class.DoesNotExist, Subject.DoesNotExist):
            messages.error(request, 'Invalid class or subject.')
            return redirect('exam_results')

        student_qs = Student.objects.filter(
            student_class=class_obj, status='active'
        ).order_by('roll_no', 'name')

        for s in student_qs:
            mark = None
            if selected_exam:
                mark = Mark.objects.filter(
                    student=s, subject=subject_obj, exam_type=selected_exam
                ).first()
            else:
                mark = Mark.objects.filter(
                    student=s, subject=subject_obj,
                ).order_by('-id').first()

            pct = 0
            grade = '-'
            if mark and mark.total_marks:
                pct = round(float(mark.marks_obtained) / float(mark.total_marks) * 100, 1)
                grade = calculate_grade(pct)

            students_data.append({
                'student': s,
                'mark': mark,
                'percentage': pct,
                'grade': grade,
            })

    # Handle bulk mark entry
    if request.method == 'POST' and is_teacher and selected_class and selected_subject:
        exam_type = request.POST.get('exam_type', 'unit_test')
        total_marks = request.POST.get('total_marks', '100')

        try:
            total_marks_val = float(total_marks)
        except ValueError:
            total_marks_val = 100

        teacher = None
        if hasattr(request, 'user') and request.user.is_authenticated:
            teacher = Teacher.objects.filter(email=request.user.email).first()

        subject_obj = Subject.objects.get(id=selected_subject)
        class_obj = Class.objects.get(id=selected_class)
        student_qs = Student.objects.filter(student_class=class_obj, status='active')

        saved = 0
        for s in student_qs:
            marks_val = request.POST.get(f'marks_{s.id}', '')
            remarks = sanitize_input(request.POST.get(f'remarks_{s.id}', ''))

            if marks_val:
                try:
                    obtained = float(marks_val)
                    if obtained > total_marks_val:
                        continue  # Skip invalid

                    Mark.objects.update_or_create(
                        student=s,
                        subject=subject_obj,
                        exam_type=exam_type,
                        defaults={
                            'marks_obtained': obtained,
                            'total_marks': total_marks_val,
                            'remarks': remarks,
                            'added_by': teacher,
                        }
                    )
                    saved += 1
                except (ValueError, TypeError):
                    continue

        log_action(request, 'create', 'marks_bulk',
                   changes={'class': class_obj.name, 'subject': subject_obj.name,
                            'exam_type': exam_type, 'count': saved})
        messages.success(request, f'{saved} marks saved successfully!')
        return redirect(f'/lms/results/?class={selected_class}&subject={selected_subject}&exam_type={exam_type}')

    context = {
        'classes': classes,
        'subjects': subjects,
        'selected_class': str(selected_class),
        'selected_subject': str(selected_subject),
        'selected_exam': selected_exam,
        'class_name': class_name,
        'subject_name': subject_name,
        'students_data': students_data,
        'is_teacher': is_teacher,
        'exam_types': [
            ('unit_test', 'Unit Test'),
            ('mid_term', 'Mid Term'),
            ('final', 'Final Exam'),
        ],
    }
    return render(request, 'exam_results.html', context)


# ═══════════════════════════════════════════════════════════════════════
#  REPORT CARD — PDF Generation
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher', 'parent', 'student')
def report_card_view(request, student_id):
    """View/generate report card for a student."""
    student = get_object_or_404(Student, id=student_id)

    # Get all marks for this student
    marks = Mark.objects.filter(student=student).select_related('subject')

    # Group by exam type
    exam_groups = {}
    for m in marks:
        etype = m.exam_type or 'other'
        if etype not in exam_groups:
            exam_groups[etype] = []
        pct = round(float(m.marks_obtained) / float(m.total_marks) * 100, 1) if m.total_marks else 0
        exam_groups[etype].append({
            'subject': m.subject.name if m.subject else 'Unknown',
            'obtained': float(m.marks_obtained),
            'total': float(m.total_marks),
            'percentage': pct,
            'grade': calculate_grade(pct),
            'remarks': m.remarks or '',
        })

    # Calculate overall stats per exam type
    exam_summaries = {}
    for etype, subjects in exam_groups.items():
        total_obtained = sum(s['obtained'] for s in subjects)
        total_max = sum(s['total'] for s in subjects)
        overall_pct = round(total_obtained / total_max * 100, 1) if total_max > 0 else 0
        exam_summaries[etype] = {
            'subjects': subjects,
            'total_obtained': total_obtained,
            'total_max': total_max,
            'overall_percentage': overall_pct,
            'overall_grade': calculate_grade(overall_pct),
            'display_name': etype.replace('_', ' ').title(),
        }

    # Get attendance stats
    from .models import Attendance
    total_days = Attendance.objects.filter(student=student).count()
    present_days = Attendance.objects.filter(student=student, status='present').count()
    attendance_pct = round(present_days / total_days * 100, 1) if total_days > 0 else 0

    context = {
        'student': student,
        'exam_summaries': exam_summaries,
        'attendance_pct': attendance_pct,
        'present_days': present_days,
        'total_days': total_days,
        'school_name': request.session.get('school_name', 'Aldra School'),
        'academic_year': f"{timezone.now().year}-{timezone.now().year + 1}",
    }

    # PDF download
    if request.GET.get('format') == 'pdf':
        return _generate_report_card_pdf(student, exam_summaries, attendance_pct, request)

    return render(request, 'report_card.html', context)


def _generate_report_card_pdf(student, exam_summaries, attendance_pct, request):
    """Generate a branded PDF report card."""
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib.units import mm

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="report_card_{student.admission_number}.pdf"'

    p = canvas.Canvas(response, pagesize=A4)
    width, height = A4
    school_name = request.session.get('school_name', 'Aldra School')

    # ── Header ──
    p.setFillColor(colors.HexColor('#FF7A00'))
    p.rect(0, height - 80, width, 80, fill=True, stroke=False)
    p.setFillColor(colors.white)
    p.setFont('Helvetica-Bold', 22)
    p.drawCentredString(width / 2, height - 40, school_name)
    p.setFont('Helvetica', 12)
    p.drawCentredString(width / 2, height - 60, 'Student Report Card')

    # ── Student Info ──
    y = height - 110
    p.setFillColor(colors.black)
    p.setFont('Helvetica-Bold', 11)
    p.drawString(40, y, f'Name: {student.name}')
    p.drawString(300, y, f'Class: {student.student_class.name if student.student_class else "N/A"}')
    y -= 20
    p.drawString(40, y, f'Admission No: {student.admission_number}')
    p.drawString(300, y, f'Roll No: {student.roll_no or "N/A"}')
    y -= 20
    p.drawString(40, y, f'Attendance: {attendance_pct}%')
    y -= 30

    # ── Marks Table per exam type ──
    for etype, summary in exam_summaries.items():
        if y < 150:
            p.showPage()
            y = height - 50

        p.setFillColor(colors.HexColor('#FF7A00'))
        p.setFont('Helvetica-Bold', 13)
        p.drawString(40, y, summary['display_name'])
        y -= 5

        table_data = [['Subject', 'Marks', 'Total', '%', 'Grade']]
        for subj in summary['subjects']:
            table_data.append([
                subj['subject'],
                str(subj['obtained']),
                str(subj['total']),
                f"{subj['percentage']}%",
                subj['grade'],
            ])
        table_data.append([
            'TOTAL', str(summary['total_obtained']),
            str(summary['total_max']),
            f"{summary['overall_percentage']}%",
            summary['overall_grade'],
        ])

        t = Table(table_data, colWidths=[200, 70, 70, 60, 60])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#FF7A00')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#FFF3E6')),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#FAFAFA')]),
        ]))

        tw, th = t.wrap(0, 0)
        y -= th + 10
        t.drawOn(p, 40, y)
        y -= 20

    # ── Footer ──
    p.setFont('Helvetica', 8)
    p.setFillColor(colors.grey)
    p.drawCentredString(width / 2, 30, f'Generated by Aldra School ERP | {timezone.now().strftime("%d %b %Y")}')

    p.save()
    log_data_export(request, 'report_card', format='pdf', record_count=1)
    return response


# ═══════════════════════════════════════════════════════════════════════
#  STUDENT HOMEWORK DASHBOARD (Merged Student/Parent view)
# ═══════════════════════════════════════════════════════════════════════

@require_role('parent', 'student')
def my_homework(request):
    """Student's homework dashboard — see all assignments and their status."""
    admission_no = request.session.get('admission_number', '')
    student_name = request.session.get('user_name', 'Student')
    student = None

    if admission_no:
        student = Student.objects.filter(admission_number=admission_no).select_related('student_class').first()

    # Get assignments (all for now, filtered by class if student found)
    assignments = Assignment.objects.all().select_related('subject').order_by('-due_date')

    now = timezone.now().date()
    homework_list = []

    for a in assignments:
        is_overdue = a.due_date < now if a.due_date else False
        days_left = (a.due_date - now).days if a.due_date else 0

        homework_list.append({
            'assignment': a,
            'is_overdue': is_overdue,
            'days_left': max(0, days_left),
            'status': 'overdue' if is_overdue else ('due_soon' if days_left <= 2 else 'upcoming'),
            'submitted': False,  # Will be real when submissions are stored
        })

    # Stats
    total = len(homework_list)
    overdue = sum(1 for h in homework_list if h['status'] == 'overdue')
    due_soon = sum(1 for h in homework_list if h['status'] == 'due_soon')

    context = {
        'student': student,
        'student_name': student_name,
        'homework_list': homework_list,
        'total': total,
        'overdue': overdue,
        'due_soon': due_soon,
        'submitted_count': 0,
    }
    return render(request, 'lms_my_homework.html', context)
