from django.contrib import admin
from .models import Profile, Teacher, Student, Class ,Subject


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
	list_display = ('user', 'role')
	list_filter = ('role',)


@admin.register(Teacher)
class TeacherAdmin(admin.ModelAdmin):
	list_display = ('name', 'email', 'department')
	search_fields = ('name', 'email')


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
	list_display = ('name', 'admission_number', 'student_email', 'student_class', 'status')
	list_filter = ('status', 'student_class')


@admin.register(Class)
class ClassAdmin(admin.ModelAdmin):
	list_display = ('name', 'grade', 'room', 'capacity', 'class_teacher')
	search_fields = ('name', 'grade')

@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
	list_display = ('name', 'assigned_class')
	search_fields = ('name',)