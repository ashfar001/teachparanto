from django.shortcuts import render
from .models import Student, Class, Subject, Attendance
from datetime import date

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
    return render(request,'students.html',)

def teachersfn(request):
    return render(request,'teachers.html',)

def classesfn(request):
    return render(request,'classes.html',)

def searchfn(request):
    return render(request,'home.html')

def reportsfn(request):
    return render(request,'report.html')