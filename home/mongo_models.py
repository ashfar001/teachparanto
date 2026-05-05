"""
mongo_models.py — MongoEngine Documents for multi-tenant school data
=====================================================================
Stored in MongoDB Atlas (aldra database).
Django ORM models in models.py remain for admin/sessions.
"""

from datetime import datetime
from mongoengine import (
    Document,
    EmbeddedDocument,
    StringField,
    EmailField,
    BooleanField,
    DateTimeField,
    IntField,
    FloatField,
    ListField,
    DictField,
    DateField,
    EmbeddedDocumentField,
    EmbeddedDocumentListField,
    BinaryField,
    FileField,
)
from django.contrib.auth.hashers import make_password, check_password


# ─────────────────────────────── School ───────────────────────────────
class School(Document):
    """Each school has a unique code and hashed password for login."""
    name          = StringField(required=True, max_length=200)
    code          = StringField(required=True, unique=True)
    password_hash = StringField(required=True)
    logo          = StringField()
    address       = StringField()
    contact_email = EmailField()
    contact_phone = StringField(max_length=20)
    board         = StringField(choices=['CBSE', 'ICSE', 'State', 'Other'], default='CBSE')
    is_active     = BooleanField(default=True)
    created_at    = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'schools',
        'indexes': ['code', 'is_active'],
        'ordering': ['-created_at'],
        'strict': False,   # ignore legacy fields in existing documents
    }

    def set_password(self, raw_password):
        """Hash and store the password."""
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        """Verify a plaintext password against the stored hash."""
        return check_password(raw_password, self.password_hash)

    def __str__(self):
        return f"{self.name} ({self.code})"


# ─────────────────────────────── Student ──────────────────────────────
class MongoStudent(Document):
    """Students imported via Excel, scoped to a school."""
    school_id        = StringField(required=True)
    name             = StringField(required=True, max_length=200)
    admission_number = StringField(required=True, max_length=50)
    student_class    = StringField(max_length=50)
    roll_no          = StringField(max_length=20)
    mobile_number    = StringField(max_length=20)
    mobile_verified_at = DateTimeField()
    password_hash    = StringField()
    must_change_password = BooleanField(default=True)
    last_login_at    = DateTimeField()
    is_active        = BooleanField(default=True)
    created_at       = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'students',
        'indexes': [
            ('school_id', 'admission_number'),
            'school_id',
        ],
        'ordering': ['name'],
        'strict': False,
    }

    def __str__(self):
        return f"{self.name} ({self.admission_number})"

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        if not self.password_hash:
            return False
        return check_password(raw_password, self.password_hash)


# ─────────────────────────────── Teacher ──────────────────────────────
class MongoTeacher(Document):
    """Teachers imported via Excel, scoped to a school."""
    school_id  = StringField(required=True)
    name       = StringField(required=True, max_length=200)
    staff_id   = StringField(required=True, max_length=50)
    email      = EmailField()
    department = StringField(max_length=50)
    mobile_number = StringField(max_length=20)
    mobile_verified_at = DateTimeField()
    password_hash = StringField()
    must_change_password = BooleanField(default=True)
    last_login_at = DateTimeField()
    is_active  = BooleanField(default=True)
    created_at = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'teachers',
        'indexes': [
            ('school_id', 'staff_id'),
            'school_id',
        ],
        'ordering': ['name'],
        'strict': False,
    }

    def __str__(self):
        return f"{self.name} ({self.staff_id})"

    def set_password(self, raw_password):
        self.password_hash = make_password(raw_password)

    def check_password(self, raw_password):
        if not self.password_hash:
            return False
        return check_password(raw_password, self.password_hash)


# ═══════════════════════════════════════════════════════════════════════
#  NEW COLLECTIONS — Phase 0 Expansion
#  All models below are scoped to school_id for multi-tenant isolation.
# ═══════════════════════════════════════════════════════════════════════

# ─────────────────────────────── Class ────────────────────────────────
class MongoClass(Document):
    """Class/Section scoped to a school."""
    school_id     = StringField(required=True)
    name          = StringField(required=True, max_length=50)
    grade         = StringField(max_length=50)
    section       = StringField(max_length=10)
    room          = StringField(max_length=50)
    capacity      = IntField(default=30, min_value=1)
    academic_year = StringField(max_length=20)
    class_teacher = StringField()  # teacher staff_id or ObjectId ref
    is_active     = BooleanField(default=True)
    created_at    = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'classes',
        'indexes': [('school_id', 'name'), 'school_id'],
        'ordering': ['name'],
    }

    def __str__(self):
        return f"{self.name} ({self.school_id})"


# ─────────────────────────────── Subject ──────────────────────────────
class MongoSubject(Document):
    """Subject assigned to a class."""
    school_id  = StringField(required=True)
    name       = StringField(required=True, max_length=100)
    class_id   = StringField()   # ref to MongoClass
    teacher_ids = ListField(StringField())  # teachers who teach this
    is_active  = BooleanField(default=True)
    created_at = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'subjects',
        'indexes': [('school_id', 'class_id'), 'school_id'],
        'ordering': ['name'],
    }

    def __str__(self):
        return self.name


# ─────────────────────────────── Attendance ───────────────────────────
class MongoAttendance(Document):
    """Daily attendance record, supports manual/RFID/face sources."""
    school_id   = StringField(required=True)
    student_id  = StringField(required=True)
    class_id    = StringField()
    date        = DateField(required=True)
    status      = StringField(
        required=True,
        choices=['present', 'absent', 'late', 'excused'],
        default='present',
    )
    source      = StringField(
        choices=['manual', 'rfid', 'face', 'qr'],
        default='manual',
    )
    confidence  = FloatField()  # face recognition confidence (0-1)
    reason      = StringField(max_length=500)
    recorded_by = StringField()  # teacher id
    notified    = BooleanField(default=False)
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'attendance',
        'indexes': [
            ('school_id', 'student_id', 'date'),  # unique per student/day
            ('school_id', 'date'),
            ('school_id', 'class_id', 'date'),
        ],
        'ordering': ['-date'],
    }

    def __str__(self):
        return f"{self.student_id} - {self.status} ({self.date})"


# ─────────────────────────────── Marks ────────────────────────────────
class MongoMark(Document):
    """Exam marks scoped to school."""
    school_id      = StringField(required=True)
    student_id     = StringField(required=True)
    subject_id     = StringField(required=True)
    exam_id        = StringField()  # ref to MongoExam
    exam_type      = StringField(choices=[
        'unit_test', 'mid_term', 'final', 'assignment', 'practical',
    ])
    marks_obtained = FloatField(required=True, min_value=0)
    total_marks    = FloatField(required=True, min_value=1)
    grade          = StringField(max_length=5)
    remarks        = StringField(max_length=1000)
    added_by       = StringField()
    created_at     = DateTimeField(default=datetime.utcnow)
    updated_at     = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'marks',
        'indexes': [
            ('school_id', 'student_id', 'subject_id', 'exam_type'),
            ('school_id', 'exam_id'),
        ],
        'ordering': ['-created_at'],
    }

    @property
    def percentage(self):
        if self.total_marks:
            return round(self.marks_obtained / self.total_marks * 100, 1)
        return 0

    def __str__(self):
        return f"{self.student_id} - {self.exam_type} ({self.percentage}%)"


# ─────────────────────────────── Exam ─────────────────────────────────
class MongoExam(Document):
    """Exam event with schedule."""
    school_id  = StringField(required=True)
    name       = StringField(required=True, max_length=200)
    exam_type  = StringField(choices=['unit_test', 'mid_term', 'final'])
    class_ids  = ListField(StringField())  # which classes
    start_date = DateField()
    end_date   = DateField()
    status     = StringField(
        choices=['draft', 'scheduled', 'ongoing', 'completed', 'published'],
        default='draft',
    )
    schedule   = DictField()  # {subject_id: {date, start_time, end_time, room}}
    created_by = StringField()
    created_at = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'exams',
        'indexes': [('school_id', 'status'), 'school_id'],
        'ordering': ['-start_date'],
    }

    def __str__(self):
        return f"{self.name} ({self.status})"


# ─────────────────────────────── Assignment ───────────────────────────
class MongoAssignment(Document):
    """Assignment/homework posted by teacher."""
    school_id    = StringField(required=True)
    title        = StringField(required=True, max_length=200)
    description  = StringField(max_length=5000)
    class_id     = StringField(required=True)
    subject_id   = StringField(required=True)
    teacher_id   = StringField(required=True)
    due_date     = DateField(required=True)
    max_marks    = FloatField(default=100)
    attachments  = ListField(StringField())  # file URLs
    status       = StringField(
        choices=['draft', 'active', 'closed'],
        default='active',
    )
    created_at   = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'assignments',
        'indexes': [
            ('school_id', 'class_id'),
            ('school_id', 'teacher_id'),
        ],
        'ordering': ['-due_date'],
    }

    def __str__(self):
        return self.title


# ─────────────────────────────── Submission ───────────────────────────
class MongoSubmission(Document):
    """Student submission for an assignment."""
    school_id     = StringField(required=True)
    assignment_id = StringField(required=True)
    student_id    = StringField(required=True)
    file_url      = StringField()
    text_content  = StringField(max_length=10000)
    submitted_at  = DateTimeField(default=datetime.utcnow)
    marks         = FloatField()
    feedback      = StringField(max_length=2000)
    graded_by     = StringField()
    graded_at     = DateTimeField()
    status        = StringField(
        choices=['pending', 'submitted', 'late', 'graded', 'returned'],
        default='pending',
    )

    meta = {
        'collection': 'submissions',
        'indexes': [
            ('assignment_id', 'student_id'),
            ('school_id', 'student_id'),
        ],
        'ordering': ['-submitted_at'],
    }

    def __str__(self):
        return f"{self.student_id} → {self.assignment_id} ({self.status})"


# ─────────────────────────────── Report Card ──────────────────────────
class MongoReportCard(Document):
    """Generated report card for a student."""
    school_id      = StringField(required=True)
    student_id     = StringField(required=True)
    exam_id        = StringField(required=True)
    academic_year  = StringField()
    overall_grade  = StringField(max_length=5)
    overall_pct    = FloatField()
    rank           = IntField()
    total_students = IntField()
    subject_results = DictField()  # {subject: {marks, total, grade, teacher_remark}}
    attendance_pct = FloatField()
    teacher_remark = StringField(max_length=1000)
    principal_remark = StringField(max_length=1000)
    pdf_url        = StringField()  # stored PDF path
    is_published   = BooleanField(default=False)
    published_at   = DateTimeField()
    created_at     = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'report_cards',
        'indexes': [
            ('school_id', 'student_id', 'exam_id'),
            ('school_id', 'exam_id'),
        ],
        'ordering': ['-created_at'],
    }

    def __str__(self):
        return f"Report: {self.student_id} - {self.overall_grade}"


# ─────────────────────────────── Message ──────────────────────────────
class MongoMessage(Document):
    """Teacher ↔ Student/Parent chat message."""
    school_id    = StringField(required=True)
    sender_type  = StringField(choices=['teacher', 'student', 'admin'])
    sender_id    = StringField(required=True)
    sender_name  = StringField()
    receiver_id  = StringField(required=True)
    receiver_name = StringField()
    content      = StringField(required=True, max_length=5000)
    thread_id    = StringField(db_index=True)  # groups conversations
    is_read      = BooleanField(default=False)
    read_at      = DateTimeField()
    created_at   = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'messages',
        'indexes': [
            ('thread_id', '-created_at'),
            ('school_id', 'receiver_id', 'is_read'),
            ('school_id', 'sender_id'),
        ],
        'ordering': ['-created_at'],
    }

    def __str__(self):
        return f"{self.sender_name} → {self.receiver_name}"


# ─────────────────────────────── Document Storage ─────────────────────
class MongoDocument(Document):
    """Student/teacher document storage (certificates, TC, etc.)."""
    school_id   = StringField(required=True)
    owner_type  = StringField(choices=['student', 'teacher'], required=True)
    owner_id    = StringField(required=True)
    doc_type    = StringField(
        required=True,
        choices=[
            'tc', 'birth_cert', 'medical', 'report_card', 'photo',
            'aadhar', 'marksheet', 'certificate', 'other',
        ],
    )
    filename    = StringField(required=True)
    file_url    = StringField(required=True)
    file_size   = IntField()  # bytes
    mime_type   = StringField()
    uploaded_by = StringField()
    is_verified = BooleanField(default=False)
    verified_by = StringField()
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'documents',
        'indexes': [
            ('school_id', 'owner_type', 'owner_id'),
            ('school_id', 'doc_type'),
        ],
        'ordering': ['-created_at'],
    }

    def __str__(self):
        return f"{self.doc_type}: {self.filename}"


# ─────────────────────────────── Transport ────────────────────────────
class RouteStop(EmbeddedDocument):
    """A stop on a bus route."""
    name      = StringField(required=True)
    latitude  = FloatField()
    longitude = FloatField()
    order     = IntField(required=True)
    pickup_time = StringField()  # "07:30"
    drop_time   = StringField()  # "15:45"


class MongoBus(Document):
    """School bus."""
    school_id       = StringField(required=True)
    number          = StringField(required=True)
    registration_no = StringField(max_length=20)
    capacity        = IntField(default=40)
    driver_name     = StringField()
    driver_phone    = StringField()
    driver_license  = StringField()
    is_active       = BooleanField(default=True)
    created_at      = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'buses',
        'indexes': ['school_id'],
    }

    def __str__(self):
        return f"Bus {self.number}"


class MongoRoute(Document):
    """Bus route with stops."""
    school_id     = StringField(required=True)
    name          = StringField(required=True)
    bus_id        = StringField()  # ref to MongoBus
    stops         = EmbeddedDocumentListField(RouteStop)
    estimated_min = IntField()  # total route time in minutes
    is_active     = BooleanField(default=True)
    created_at    = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'routes',
        'indexes': ['school_id'],
    }

    def __str__(self):
        return self.name


class MongoStudentTransport(Document):
    """Student assigned to a transport route."""
    school_id   = StringField(required=True)
    student_id  = StringField(required=True)
    route_id    = StringField(required=True)
    stop_name   = StringField()
    pickup_time = StringField()
    drop_time   = StringField()
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'student_transport',
        'indexes': [('school_id', 'student_id'), 'route_id'],
    }

    def __str__(self):
        return f"{self.student_id} → {self.route_id}"


# ─────────────────────────────── AI Insights Cache ────────────────────
class MongoAIInsight(Document):
    """Cached AI-generated insights for dashboard display."""
    school_id   = StringField(required=True)
    insight_type = StringField(choices=[
        'at_risk', 'trend', 'recommendation', 'summary', 'prediction',
    ])
    title       = StringField(required=True)
    description = StringField()
    severity    = StringField(choices=['info', 'warning', 'critical'])
    data        = DictField()  # structured data for charts/tables
    model_used  = StringField()  # which AI model generated this
    expires_at  = DateTimeField()
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'ai_insights',
        'indexes': [('school_id', 'insight_type'), '-created_at'],
        'ordering': ['-created_at'],
    }

    def __str__(self):
        return f"[{self.insight_type}] {self.title}"


# ═══════════════════════════════════════════════════════════════════════
#  SUPER ADMIN — Platform-level models (company controls all schools)
# ═══════════════════════════════════════════════════════════════════════

PLAN_CHOICES = ['trial', 'free', 'basic', 'premium', 'enterprise']
SUB_STATUS_CHOICES = ['trial', 'active', 'overdue', 'suspended', 'cancelled']


class SchoolPlan(EmbeddedDocument):
    """Granular feature flags + billing, embedded in SchoolProfile."""
    plan_type        = StringField(choices=PLAN_CHOICES, default='trial')
    max_students     = IntField(default=200)
    max_teachers     = IntField(default=30)
    monthly_amount   = FloatField(default=0)         # INR/month charged to school
    trial_ends       = DateTimeField()
    # ── Feature toggles (individually switchable by super admin) ──
    has_fee_mgmt     = BooleanField(default=False)
    has_lms          = BooleanField(default=True)
    has_transport    = BooleanField(default=False)
    has_ai           = BooleanField(default=False)
    has_events       = BooleanField(default=True)
    has_documents    = BooleanField(default=False)
    has_comms        = BooleanField(default=True)
    has_reports      = BooleanField(default=True)
    has_face_recog   = BooleanField(default=False)
    has_timetable    = BooleanField(default=True)


class SchoolProfile(Document):
    """
    Full school profile managed by super admin.
    Linked to School (auth) by school_code.
    """
    school_code      = StringField(required=True, unique=True)
    school_type      = StringField(
        choices=['CBSE', 'ICSE', 'State', 'Government', 'International', 'Other'],
        default='CBSE'
    )
    city             = StringField(max_length=100)
    state            = StringField(max_length=100)
    address          = StringField(max_length=500)
    contact_email    = StringField(max_length=200)
    contact_phone    = StringField(max_length=20)
    website          = StringField(max_length=200)
    established_year = IntField()
    principal_name   = StringField(max_length=200)
    principal_phone  = StringField(max_length=20)
    principal_email  = StringField(max_length=200)
    affiliation_no   = StringField(max_length=100)   # CBSE/board affiliation number
    plan             = EmbeddedDocumentField(SchoolPlan, default=SchoolPlan)
    sub_status       = StringField(choices=SUB_STATUS_CHOICES, default='trial')
    is_demo          = BooleanField(default=False)   # test/demo school — no billing
    notes            = StringField(max_length=2000)
    onboarded_by     = StringField()
    onboarded_at     = DateTimeField(default=datetime.utcnow)
    last_active      = DateTimeField()
    last_login_at    = DateTimeField()
    login_count      = IntField(default=0)
    is_active        = BooleanField(default=True)

    meta = {
        'collection': 'school_profiles',
        'indexes': ['school_code', 'sub_status', 'school_type'],
        'ordering': ['-onboarded_at'],
        'strict': False,
    }

    def __str__(self):
        return f"Profile: {self.school_code}"


class SchoolPayment(Document):
    """Monthly subscription payment from a school to our platform."""
    school_code      = StringField(required=True)
    school_name      = StringField()
    amount           = FloatField(required=True, min_value=0)
    month            = StringField(required=True)       # "2026-05"
    payment_date     = DateField()
    payment_method   = StringField(choices=['cash', 'upi', 'bank_transfer', 'cheque', 'other'], default='upi')
    reference_no     = StringField(max_length=100)
    status           = StringField(choices=['paid', 'pending', 'overdue', 'waived'], default='paid')
    notes            = StringField(max_length=500)
    recorded_by      = StringField()
    created_at       = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'school_payments',
        'indexes': [('school_code', 'month'), 'status', '-created_at'],
        'ordering': ['-created_at'],
    }

    def __str__(self):
        return f"{self.school_code} — {self.month} — ₹{self.amount} ({self.status})"


# ═══════════════════════════════════════════════════════════════════════
#  FEE MANAGEMENT — School collects fees from students
# ═══════════════════════════════════════════════════════════════════════

class FeeComponent(EmbeddedDocument):
    """One line item in a fee structure (e.g. Tuition, Transport, Library)."""
    name      = StringField(required=True)
    amount    = FloatField(required=True, min_value=0)
    is_optional = BooleanField(default=False)


class MongoFeeStructure(Document):
    """Annual/term fee structure defined per class."""
    school_id   = StringField(required=True)
    name        = StringField(required=True, max_length=200)   # e.g. "Class 10 - 2025-26"
    class_name  = StringField(max_length=50)
    academic_year = StringField(max_length=20)
    term        = StringField(choices=['annual', 'term1', 'term2', 'term3', 'monthly'], default='annual')
    components  = EmbeddedDocumentListField(FeeComponent)
    due_date    = DateField()
    is_active   = BooleanField(default=True)
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'fee_structures',
        'indexes': [('school_id', 'class_name'), 'school_id'],
        'ordering': ['-created_at'],
    }

    @property
    def total_amount(self):
        return sum(c.amount for c in self.components)

    def __str__(self):
        return self.name


class MongoFeeCollection(Document):
    """A fee payment recorded for a student."""
    school_id       = StringField(required=True)
    student_id      = StringField(required=True)
    student_name    = StringField()
    student_class   = StringField()
    fee_structure_id = StringField()
    amount_due      = FloatField(required=True, min_value=0)
    amount_paid     = FloatField(default=0, min_value=0)
    discount        = FloatField(default=0)
    fine            = FloatField(default=0)
    term            = StringField(max_length=50)
    academic_year   = StringField(max_length=20)
    payment_date    = DateField()
    payment_method  = StringField(choices=['cash', 'upi', 'bank_transfer', 'cheque', 'online', 'other'], default='cash')
    receipt_no      = StringField(max_length=50)
    status          = StringField(choices=['paid', 'partial', 'pending', 'overdue', 'waived'], default='pending')
    remarks         = StringField(max_length=500)
    collected_by    = StringField()
    created_at      = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'fee_collections',
        'indexes': [
            ('school_id', 'student_id'),
            ('school_id', 'status'),
            ('school_id', 'academic_year'),
        ],
        'ordering': ['-created_at'],
    }

    @property
    def balance(self):
        return round(self.amount_due - self.amount_paid - self.discount + self.fine, 2)

    def __str__(self):
        return f"{self.student_name} — ₹{self.amount_paid}/{self.amount_due} ({self.status})"


# ═══════════════════════════════════════════════════════════════════════
#  GROWTH TIMELINE — Student milestones & achievements
# ═══════════════════════════════════════════════════════════════════════

class MongoMilestone(Document):
    """A logged achievement or growth event for a student."""
    school_id   = StringField(required=True)
    student_id  = StringField(required=True)
    title       = StringField(required=True, max_length=200)
    description = StringField(max_length=1000)
    category    = StringField(choices=[
        'academic', 'behaviour', 'sports', 'arts', 'leadership',
        'attendance', 'health', 'other'
    ], default='academic')
    icon        = StringField(max_length=10, default='⭐')  # emoji
    is_positive = BooleanField(default=True)
    logged_by   = StringField()   # teacher name/id
    event_date  = DateField()
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'milestones',
        'indexes': [('school_id', 'student_id'), ('school_id', '-event_date')],
        'ordering': ['-event_date'],
    }

    def __str__(self):
        return f"{self.student_id}: {self.title}"


# ═══════════════════════════════════════════════════════════════════════
#  EVENT CALENDAR — School events with RSVP
# ═══════════════════════════════════════════════════════════════════════

class MongoEvent(Document):
    """School event (PTM, sports day, trip, etc.)."""
    school_id   = StringField(required=True)
    title       = StringField(required=True, max_length=200)
    description = StringField(max_length=2000)
    event_type  = StringField(choices=[
        'ptm', 'sports', 'cultural', 'trip', 'exam', 'holiday',
        'meeting', 'workshop', 'other'
    ], default='other')
    event_date  = DateField(required=True)
    end_date    = DateField()
    start_time  = StringField(max_length=10)   # "09:00"
    end_time    = StringField(max_length=10)
    venue       = StringField(max_length=200)
    target_audience = ListField(StringField())  # ['all', 'class_10', 'teachers']
    rsvp_required   = BooleanField(default=False)
    rsvp_deadline   = DateField()
    created_by  = StringField()
    is_published = BooleanField(default=True)
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'events',
        'indexes': [('school_id', 'event_date'), 'school_id'],
        'ordering': ['event_date'],
    }

    def __str__(self):
        return f"{self.title} ({self.event_date})"


class MongoEventRSVP(Document):
    """RSVP response to an event."""
    school_id   = StringField(required=True)
    event_id    = StringField(required=True)
    user_id     = StringField(required=True)
    user_name   = StringField()
    user_role   = StringField()   # 'parent', 'teacher', 'student'
    response    = StringField(choices=['attending', 'not_attending', 'maybe'], default='attending')
    guests      = IntField(default=0)
    note        = StringField(max_length=500)
    created_at  = DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'event_rsvps',
        'indexes': [('event_id', 'user_id'), 'event_id'],
        'ordering': ['-created_at'],
    }

    def __str__(self):
        return f"{self.user_name} → {self.event_id} ({self.response})"
