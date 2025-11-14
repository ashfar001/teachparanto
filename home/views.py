from django.shortcuts import render, get_object_or_404, redirect
from .models import Student, Class, Subject, Attendance, Teacher, Assignment, Announcement, Profile
from datetime import date, timedelta
from django.utils import timezone
import csv
import io
from django.http import HttpResponse
from django.contrib import messages
from .forms import StudentForm, TeacherForm, ClassForm, BulkMarkForm
from .models import Mark
from .forms import AssignmentForm, AnnouncementForm
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.http import HttpResponse
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Table, TableStyle
import json
from .forms import RegistrationForm
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.http import url_has_allowed_host_and_scheme
from .forms import StudentForm
from django.contrib.auth.models import User
from django.db import transaction
from django.contrib import messages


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
        'selected_date': selected_date,
        'present': present,
        'late': late,
        'absent': absent,
        'excused': excused,
        'attendance_rate': round(attendance_rate, 1),
    }

    return render(request, 'attendance.html', context)

def homefn(request):
    # If the logged-in user is a parent (linked to at least one Student), send them to the parent dashboard
    if request.user.is_authenticated:
        is_parent = Student.objects.filter(parent_user=request.user).exists()
        if is_parent:
            return redirect('parent_dashboard')

    # Otherwise render admin/general dashboard with live counts
    total_students = Student.objects.filter(status='active').count()
    total_teachers = Teacher.objects.count()
    total_classes = Class.objects.count()
    current_year = timezone.now().year
    academic_year = f"{current_year}-{current_year+1}"

    return render(request, 'home.html', {
        'total_students': total_students,
        'total_teachers': total_teachers,
        'total_classes': total_classes,
        'academic_year': academic_year,
    })

def classfn(request):
    return render(request,'class.html',)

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

    # Mock grade distribution for demo (replace with real data later)
    grade_distribution = [25, 35, 20, 15, 5]  # A, B, C, D, F

    # Mock performance data for demo (replace with real data later)
    performance_data = [
        {
            'label': 'Class Average',
            'data': [85, 78, 82, 75, 80],
            'fill': True,
            'backgroundColor': 'rgba(255, 128, 10, 0.2)',
            'borderColor': 'rgb(255, 128, 10)',
            'pointBackgroundColor': 'rgb(255, 128, 10)',
            'pointBorderColor': '#fff',
            'pointHoverBackgroundColor': '#fff',
            'pointHoverBorderColor': 'rgb(255, 128, 10)'
        }
    ]

    # Get class stats
    class_stats = []
    for class_obj in Class.objects.all():
        class_attendance = attendance_qs.filter(student__student_class=class_obj)
        total_class_attendance = class_attendance.count()
        present_class_attendance = class_attendance.filter(status='present').count()
        attendance_rate = round((present_class_attendance / total_class_attendance * 100) if total_class_attendance > 0 else 0, 1)
        
        # Mock average grade and trend for demo
        avg_grade = round(sum([85, 78, 82, 75, 80])/5, 1)  # Replace with real data
        trend = 1  # 1 for up, -1 for down, 0 for neutral

        class_stats.append({
            'class_name': class_obj.name,
            'total_students': class_obj.students.filter(status='active').count(),
            'attendance_rate': attendance_rate,
            'avg_grade': avg_grade,
            'trend': trend
        })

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
        'performance_data': json.dumps(performance_data),
        'class_stats': class_stats,
    }

    return render(request, 'reports.html', context)

def student_view(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    return render(request, 'student_view.html', {'student': student})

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

def teacher_view(request, teacher_id):
    teacher = get_object_or_404(Teacher, id=teacher_id)
    return render(request, 'teacher_view.html', {'teacher': teacher})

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


@login_required
def my_profile(request):
    """Allow a logged-in student to edit their Student record, or show parent their children."""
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


@login_required
def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('home')

@login_required
def marks_view(request):
    # Get filters
    selected_class = request.GET.get('class')
    selected_subject = request.GET.get('subject')

    # For teachers/staff
    if request.user.is_staff or request.user.profile.role == 'teacher':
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

@login_required
@login_required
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

@login_required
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

@login_required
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

@login_required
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

@login_required
def announcements_view(request):
    announcements = Announcement.objects.all().select_related('created_by')
    if request.method == 'POST' and (request.user.is_staff or request.user.profile.role == 'teacher'):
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
            messages.success(request, 'Announcement posted successfully!')
            return redirect('announcements')
    else:
        form = AnnouncementForm()
    
    return render(request, 'announcements.html', {
        'announcements': announcements,
        'form': form
    })


@login_required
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


@login_required
def parent_dashboard(request):
    """Parent-facing dashboard: shows children, recent marks, attendance summary, and announcements.

    Assumptions:
    - Parent users are linked via Student.parent_user FK (Student.parent_user -> User).
    - Profile.role does not currently include 'parent' in models; we therefore rely on the parent_user relation for authorization.
    """
    # Find students linked to this user via parent_user
    children = Student.objects.filter(parent_user=request.user).select_related('student_class')

    # Prepare student summaries
    student_summaries = []
    for child in children:
        # recent marks (last 5)
        recent_marks = Mark.objects.filter(student=child).select_related('subject').order_by('-date')[:5]

        # average percentage across marks (safe)
        marks_qs = Mark.objects.filter(student=child)
        avg_pct = None
        if marks_qs.exists():
            total_percentage = 0
            count = 0
            for m in marks_qs:
                try:
                    pct = m.percentage()
                    total_percentage += pct
                    count += 1
                except Exception:
                    continue
            avg_pct = round((total_percentage / count), 1) if count else None

        # attendance over last 30 days
        today = timezone.now().date()
        start_date = today - timedelta(days=30)
        attendance_qs = Attendance.objects.filter(student=child, date__gte=start_date)
        total_att = attendance_qs.count()
        present = attendance_qs.filter(status='present').count()
        attendance_pct = round((present / total_att * 100), 1) if total_att else None

        student_summaries.append({
            'student': child,
            'recent_marks': recent_marks,
            'avg_pct': avg_pct,
            'attendance_pct': attendance_pct,
        })

    # recent announcements
    announcements = Announcement.objects.all().order_by('-created_at')[:6]

    context = {
        'student_summaries': student_summaries,
        'children': children,
        'announcements': announcements,
    }

    return render(request, 'parent_dashboard.html', context)


@login_required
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