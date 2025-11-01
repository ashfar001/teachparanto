from django.db import models
from django.utils import timezone
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver


# ----------------------------- Teacher Model -----------------------------
class Teacher(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=15, blank=True, null=True)
    subject_specialization = models.CharField(max_length=100, blank=True, null=True)

    DEPARTMENT_CHOICES = [
        ('Science', 'Science'),
        ('Arts', 'Arts'),
        ('Commerce', 'Commerce'),
        ('Languages', 'Languages'),
        ('Physical', 'Physical Education'),
    ]
    department = models.CharField(max_length=30, choices=DEPARTMENT_CHOICES, blank=True, null=True)
    subjects = models.ManyToManyField('Subject', blank=True, related_name='teachers')

    def __str__(self):
        return self.name


# ----------------------------- Subject Model -----------------------------
class Subject(models.Model):
    name = models.CharField(max_length=100)
    assigned_class = models.ForeignKey(
        'Class', on_delete=models.CASCADE, related_name="subjects", blank=True, null=True
    )

    def __str__(self):
        if self.assigned_class:
            return f"{self.name} - {self.assigned_class.name}"
        return self.name


# ----------------------------- Class Model -----------------------------
class Class(models.Model):
    name = models.CharField(max_length=50, unique=True)
    grade = models.CharField(max_length=50, blank=True, null=True)
    room = models.CharField(max_length=50, blank=True, null=True)
    capacity = models.PositiveIntegerField(default=30)
    academic_year = models.CharField(max_length=20, blank=True, null=True)
    class_teacher = models.OneToOneField(
        Teacher, on_delete=models.SET_NULL, null=True, blank=True, related_name="class_in_charge"
    )

    def __str__(self):
        return self.name


# ----------------------------- Student Model -----------------------------
class Student(models.Model):
    name = models.CharField(max_length=100)
    admission_number = models.CharField(max_length=50, null=True, blank=True)  # Also used as RFID
    student_email = models.EmailField(unique=True, blank=True, null=True)
    roll_no = models.CharField(max_length=20)
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, related_name="students")
    date_of_birth = models.DateField(blank=True, null=True)
    parent_contact = models.CharField(max_length=15, blank=True, null=True)
    student_address = models.TextField(blank=True, null=True)
    student_photo = models.ImageField(upload_to="student_photos/", blank=True, null=True)

    # Additional details
    gender = models.CharField(
        max_length=10,
        choices=[('M', 'Male'), ('F', 'Female'), ('O', 'Other')],
        blank=True, null=True
    )
    blood_group = models.CharField(max_length=3, blank=True, null=True)
    enrollment_date = models.DateField(blank=True, null=True)
    guardian_name = models.CharField(max_length=100, blank=True, null=True)
    guardian_email = models.EmailField(blank=True, null=True)
    parent_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='children'
    )
    emergency_contact = models.CharField(max_length=20, blank=True, null=True)
    status = models.CharField(
        max_length=10, choices=[('active', 'Active'), ('inactive', 'Inactive')], default='active'
    )
    previous_school = models.CharField(max_length=200, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.name} ({self.admission_number})"


# ----------------------------- Attendance Model -----------------------------
class Attendance(models.Model):
    STATUS_CHOICES = [
        ('present', 'Present'),
        ('late', 'Late'),
        ('absent', 'Absent'),
        ('excused', 'Excused'),
    ]

    student = models.ForeignKey('Student', on_delete=models.CASCADE, related_name="attendance_records")
    date = models.DateField(default=timezone.now)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='present')
    reason = models.TextField(blank=True, null=True)
    recorded_by = models.ForeignKey(Teacher, on_delete=models.SET_NULL, null=True, blank=True)
    notified = models.BooleanField(default=False)
    notified_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=20, default='manual')  # manual / RFID

    class Meta:
        unique_together = ('student', 'date')
        ordering = ['-date']

    def __str__(self):
        return f"{self.student.name} - {self.status} ({self.date})"


# ----------------------------- Attendance Notification Model -----------------------------
class AttendanceNotification(models.Model):
    SENT_VIA = [
        ('webpush', 'WebPush'),
        ('email', 'Email'),
        ('sms', 'SMS'),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendance_notifications')
    message = models.TextField()
    sent_via = models.CharField(max_length=20, choices=SENT_VIA, default='webpush')
    delivered = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Notif for {self.student.name} @ {self.created_at} via {self.sent_via}"


# ----------------------------- Assignment Model -----------------------------
class Assignment(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, null=True)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    assigned_date = models.DateField(default=timezone.now)
    due_date = models.DateField()
    file = models.FileField(upload_to="assignments/", blank=True, null=True)

    def __str__(self):
        return f"{self.title} ({self.subject.name})"


# ----------------------------- Announcement Model -----------------------------
class Announcement(models.Model):
    image = models.ImageField(upload_to='announcements/', blank=True, null=True)
    image1 = models.ImageField(upload_to='announcements/', blank=True, null=True)
    image2 = models.ImageField(upload_to='announcements/', blank=True, null=True)
    title = models.CharField(max_length=200)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(Teacher, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return self.title


# ----------------------------- Marks -----------------------------
class Mark(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='marks')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    exam_type = models.CharField(max_length=50, choices=[
        ('unit_test', 'Unit Test'),
        ('mid_term', 'Mid Term'),
        ('final', 'Final Exam')
    ])
    marks_obtained = models.DecimalField(max_digits=5, decimal_places=2)
    total_marks = models.DecimalField(max_digits=5, decimal_places=2)
    date = models.DateField(default=timezone.now)
    remarks = models.TextField(blank=True, null=True)
    added_by = models.ForeignKey(Teacher, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('student', 'subject', 'exam_type')
        ordering = ['-date']

    def __str__(self):
        return f"{self.student.name} - {self.subject.name} ({self.exam_type})"

    def percentage(self):
        return (self.marks_obtained / self.total_marks * 100) if self.total_marks else 0

    def grade(self):
        percentage = self.percentage()
        if percentage >= 90:
            return 'A+'
        elif percentage >= 80:
            return 'A'
        elif percentage >= 70:
            return 'B+'
        elif percentage >= 60:
            return 'B'
        elif percentage >= 50:
            return 'C'
        else:
            return 'F'

# ----------------------------- User Profile (roles) -----------------------------
class Profile(models.Model):
    ROLE_CHOICES = [
        ('student', 'Student'),
        ('teacher', 'Teacher'),
        ('admin', 'Admin'),
    ]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='student')

    def __str__(self):
        return f"{self.user.username} ({self.role})"


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)
    else:
        try:
            instance.profile.save()
        except Exception:
            # in cases where profile missing, create one
            Profile.objects.get_or_create(user=instance)
