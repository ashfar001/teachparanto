from django.shortcuts import render, get_object_or_404, redirect
from .models import Student, Class, Subject, Attendance, Teacher, Assignment, Announcement
from datetime import date
from django.contrib import messages
from .forms import StudentForm, TeacherForm, ClassForm, AssignmentForm, AnnouncementForm
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from .forms import RegistrationForm
from django.contrib.auth.decorators import login_required

def attendance_dashboard(request):
    classes = Class.objects.all()
    subjects = Subject.objects.all()
    students = Student.objects.all()

    # Filters
    selected_class = request.GET.get('class')
    selected_subject = request.GET.get('subject')
    selected_date = request.GET.get('date', date.today())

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
    return render(request,'home.html',)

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
    return render(request,'report.html')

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
            user = form.save()
            messages.success(request, 'Registration successful. You can now log in.')
            return redirect('login')
    else:
        form = RegistrationForm()
    return render(request, 'register.html', {'form': form})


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
                return redirect('home')
        messages.error(request, 'Invalid username or password.')
    else:
        form = AuthenticationForm()
    return render(request, 'login.html', {'form': form})


@login_required
def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('home')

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