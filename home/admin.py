from django.contrib import admin
from .models import Profile, Teacher, Student, Class, Subject, Mark, Period, TimetableEntry, Notification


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

@admin.register(Mark)
class MarkAdmin(admin.ModelAdmin):
    list_display = ('student', 'subject', 'exam_type', 'marks_obtained', 'total_marks', 'grade', 'added_by')
    list_filter = ('exam_type', 'subject', 'student__student_class')
    search_fields = ('student__name', 'subject__name')
    
    def grade(self, obj):
        return obj.grade()


@admin.register(Period)
class PeriodAdmin(admin.ModelAdmin):
    list_display = ('number', 'start_time', 'end_time', 'is_break', 'label')
    ordering = ('number',)


@admin.register(TimetableEntry)
class TimetableEntryAdmin(admin.ModelAdmin):
    list_display = ('day', 'period', 'class_room', 'subject', 'teacher', 'is_substitution')
    list_filter = ('day', 'class_room', 'teacher', 'is_substitution')
    search_fields = ('subject__name', 'teacher__name', 'class_room__name')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'recipient_role', 'category', 'is_read', 'created_at')
    list_filter = ('recipient_role', 'category', 'is_read')
    search_fields = ('title', 'message')
    ordering = ('-created_at',)