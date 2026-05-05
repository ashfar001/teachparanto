from django.db import models
from django.utils import timezone
from datetime import timedelta, date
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
        ('student', 'Student'),       # Student = Parent (merged portal)
        ('teacher', 'Teacher'),
        ('accountant', 'Accountant'),  # Finance access (Phase 2)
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


# ----------------------------- Period (Time Slots) -----------------------------
class Period(models.Model):
    """Defines a time slot in the school day (e.g., Period 1: 08:00–08:45)."""
    number     = models.PositiveIntegerField()
    start_time = models.TimeField()
    end_time   = models.TimeField()
    is_break   = models.BooleanField(default=False)
    label      = models.CharField(max_length=50, blank=True, default='')  # e.g., "Lunch Break"

    class Meta:
        ordering = ['number']

    def __str__(self):
        if self.is_break:
            return f"Break ({self.label or 'Break'}) — {self.start_time.strftime('%H:%M')}–{self.end_time.strftime('%H:%M')}"
        return f"Period {self.number} — {self.start_time.strftime('%H:%M')}–{self.end_time.strftime('%H:%M')}"

    def is_active_now(self):
        """Return True if the current time falls within this period."""
        from datetime import datetime
        now = datetime.now().time()
        return self.start_time <= now <= self.end_time


# ----------------------------- Timetable Entry -----------------------------
class TimetableEntry(models.Model):
    """One cell in the weekly timetable grid: Day × Period × Class."""
    DAY_CHOICES = [
        (0, 'Monday'),
        (1, 'Tuesday'),
        (2, 'Wednesday'),
        (3, 'Thursday'),
        (4, 'Friday'),
        (5, 'Saturday'),
    ]

    day        = models.IntegerField(choices=DAY_CHOICES)
    period     = models.ForeignKey(Period, on_delete=models.CASCADE, related_name='timetable_entries')
    class_room = models.ForeignKey(Class, on_delete=models.CASCADE, related_name='timetable_entries')
    subject    = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='timetable_entries')
    teacher    = models.ForeignKey(Teacher, on_delete=models.CASCADE, related_name='timetable_entries')

    # Substitution support
    is_substitution   = models.BooleanField(default=False)
    original_teacher  = models.ForeignKey(
        Teacher, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='substituted_entries'
    )
    substitution_date = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = ('day', 'period', 'class_room')
        ordering = ['day', 'period__number']

    def __str__(self):
        return f"{self.get_day_display()} P{self.period.number}: {self.subject.name} ({self.class_room.name}) — {self.teacher.name}"


# ----------------------------- Notification -----------------------------
class Notification(models.Model):
    """System-wide notification for any role."""
    CATEGORY_CHOICES = [
        ('urgent', 'Urgent'),
        ('attendance', 'Attendance'),
        ('academic', 'Academic'),
        ('assignment', 'Assignment'),
        ('general', 'General'),
        ('system', 'System'),
    ]

    # Targeting
    recipient_role = models.CharField(max_length=20, db_index=True)  # 'admin', 'teacher', 'parent'
    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        null=True, blank=True, related_name='notifications'
    )
    school_id      = models.CharField(max_length=100, blank=True, db_index=True)

    # Content
    title      = models.CharField(max_length=200)
    message    = models.TextField()
    category   = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='general')
    action_url = models.CharField(max_length=300, blank=True)  # Link to relevant page

    # State
    is_read    = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['recipient_role', 'is_read', '-created_at']),
            models.Index(fields=['school_id', 'recipient_role', '-created_at']),
        ]

    def __str__(self):
        return f"[{self.category}] {self.title} → {self.recipient_role}"


# ----------------------------- GroupMessage -----------------------------
class GroupMessage(models.Model):
    group_name = models.CharField(max_length=100)
    group_type = models.CharField(max_length=20)  # 'class', 'ptma', 'school'
    school_id = models.CharField(max_length=50, blank=True)
    sender_name = models.CharField(max_length=100)
    sender_role = models.CharField(max_length=20)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.group_name}] {self.sender_name}: {self.content[:40]}"


# ----------------------------- DailyLog -----------------------------
class DailyLog(models.Model):
    teacher_name = models.CharField(max_length=100)
    teacher_id = models.CharField(max_length=50)
    student_class = models.ForeignKey('Class', on_delete=models.SET_NULL, null=True, blank=True)
    subject = models.CharField(max_length=100)
    log_date = models.DateField(default=date.today)
    period_number = models.IntegerField(default=1)
    topic_covered = models.TextField()
    homework = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-log_date', '-period_number']

    def __str__(self):
        return f"{self.teacher_name} - {self.subject} ({self.log_date})"


# ----------------------------- Material -----------------------------
class Material(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to='materials/')
    file_type = models.CharField(max_length=20, blank=True)  # pdf, doc, image, other
    student_class = models.ForeignKey('Class', on_delete=models.SET_NULL, null=True, blank=True)
    subject = models.CharField(max_length=100, blank=True)
    uploaded_by = models.CharField(max_length=100)
    school_id = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


# ----------------------------- HealthRecord -----------------------------
class HealthRecord(models.Model):
    student = models.ForeignKey('Student', on_delete=models.CASCADE, related_name='health_records')
    record_type = models.CharField(max_length=30)  # 'allergy', 'condition', 'incident', 'note'
    title = models.CharField(max_length=200)
    description = models.TextField()
    severity = models.CharField(max_length=10, default='low')  # low, medium, high
    recorded_by = models.CharField(max_length=100)
    record_date = models.DateField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.student.name} - {self.title}"


# ----------------------------- LeaveRequest -----------------------------
class LeaveRequest(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('approved', 'Approved'), ('denied', 'Denied')]
    teacher_name = models.CharField(max_length=100)
    teacher_id = models.CharField(max_length=50)
    leave_type = models.CharField(max_length=30)  # sick, personal, emergency, other
    from_date = models.DateField()
    to_date = models.DateField()
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.teacher_name} - {self.leave_type} ({self.from_date})"


class CallbackTicket(models.Model):
    STATUS_CHOICES = [('open', 'Open'), ('scheduled', 'Scheduled'), ('closed', 'Closed')]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='callback_tickets')
    parent_name = models.CharField(max_length=100)
    teacher = models.ForeignKey(Teacher, on_delete=models.SET_NULL, null=True, blank=True, related_name='callback_tickets')
    topic = models.CharField(max_length=160)
    preferred_slot = models.CharField(max_length=120, blank=True)
    message = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='open')
    teacher_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Callback for {self.student.name} - {self.topic}"


class ExamApplication(models.Model):
    STATUS_CHOICES = [('submitted', 'Submitted'), ('reviewed', 'Reviewed'), ('approved', 'Approved'), ('rejected', 'Rejected')]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='exam_applications')
    exam_name = models.CharField(max_length=160)
    subject = models.CharField(max_length=100, blank=True)
    reason = models.TextField(blank=True)
    performance_note = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='submitted')
    reviewer_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.exam_name} - {self.student.name}"


class OnlineExam(models.Model):
    STATUS_CHOICES = [('draft', 'Draft'), ('published', 'Published'), ('closed', 'Closed')]
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    student_class = models.ForeignKey(Class, on_delete=models.CASCADE, related_name='online_exams')
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True, related_name='online_exams')
    created_by = models.ForeignKey(Teacher, on_delete=models.SET_NULL, null=True, blank=True, related_name='online_exams')
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    shuffle_questions = models.BooleanField(default=False)
    one_question_at_time = models.BooleanField(default=True)
    require_fullscreen = models.BooleanField(default=True)
    require_camera = models.BooleanField(default=False)
    auto_submit_violations = models.PositiveIntegerField(default=3)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='draft')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def total_marks(self):
        return sum(q.marks for q in self.questions.all())

    def __str__(self):
        return self.title


class OnlineExamQuestion(models.Model):
    QUESTION_TYPES = [('mcq', 'Multiple Choice'), ('short', 'Short Answer')]
    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name='questions')
    question_text = models.TextField()
    question_type = models.CharField(max_length=10, choices=QUESTION_TYPES, default='mcq')
    options = models.TextField(blank=True, help_text='One option per line for MCQ')
    correct_answer = models.CharField(max_length=300, blank=True)
    marks = models.PositiveIntegerField(default=1)
    time_limit_seconds = models.PositiveIntegerField(default=60)
    order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['order', 'id']

    def option_list(self):
        return [opt.strip() for opt in self.options.splitlines() if opt.strip()]

    def __str__(self):
        return f"{self.exam.title} Q{self.order}"


class OnlineExamAttempt(models.Model):
    STATUS_CHOICES = [('in_progress', 'In Progress'), ('submitted', 'Submitted')]
    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name='attempts')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='online_exam_attempts')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='in_progress')
    score = models.FloatField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('exam', 'student')
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.student.name} - {self.exam.title}"


class OnlineExamAnswer(models.Model):
    attempt = models.ForeignKey(OnlineExamAttempt, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(OnlineExamQuestion, on_delete=models.CASCADE, related_name='answers')
    answer_text = models.TextField(blank=True)
    is_correct = models.BooleanField(default=False)
    marks_awarded = models.FloatField(default=0)
    answered_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('attempt', 'question')


class ExamProctorEvent(models.Model):
    SEVERITY_CHOICES = [('low', 'Low'), ('medium', 'Medium'), ('high', 'High')]
    EVENT_TYPES = [
        ('tab_changed', 'Tab Changed'),
        ('window_blur', 'Window Blur'),
        ('fullscreen_exit', 'Fullscreen Exit'),
        ('copy_attempt', 'Copy Attempt'),
        ('paste_attempt', 'Paste Attempt'),
        ('context_menu', 'Context Menu'),
        ('camera_blocked', 'Camera Blocked'),
        ('camera_ready', 'Camera Ready'),
        ('auto_submitted', 'Auto Submitted'),
        ('time_expired', 'Time Expired'),
    ]
    attempt = models.ForeignKey(OnlineExamAttempt, on_delete=models.CASCADE, related_name='proctor_events')
    exam = models.ForeignKey(OnlineExam, on_delete=models.CASCADE, related_name='proctor_events')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='exam_proctor_events')
    event_type = models.CharField(max_length=40, choices=EVENT_TYPES)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default='medium')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class StudentLeaveRequest(models.Model):
    STATUS_CHOICES = [('pending', 'Pending'), ('approved', 'Approved'), ('denied', 'Denied')]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='leave_applications')
    from_date = models.DateField()
    to_date = models.DateField()
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    teacher_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.student.name} leave ({self.from_date})"
