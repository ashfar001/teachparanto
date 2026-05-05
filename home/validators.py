"""
validators.py — Input validation for Aldra School ERP
=======================================================
Centralized validation for all user-submitted data.
Used by views before saving to database.

Usage:
    from home.validators import validate_student_data, validate_mark_data
    
    errors = validate_student_data(request.POST)
    if errors:
        for error in errors:
            messages.error(request, error)
        return redirect('students')
"""

import re
from datetime import date, datetime


# ═══════════════════════════════════════════════════════════════════════
#  VALIDATION HELPERS
# ═══════════════════════════════════════════════════════════════════════

def _check_required(data, field, label):
    """Check if a required field is present and non-empty."""
    value = data.get(field, '').strip() if isinstance(data.get(field), str) else data.get(field)
    if not value:
        return f'{label} is required.'
    return None


def _check_max_length(data, field, label, max_len):
    """Check if a field exceeds maximum length."""
    value = data.get(field, '')
    if isinstance(value, str) and len(value) > max_len:
        return f'{label} must be {max_len} characters or less.'
    return None


def _check_email_format(data, field, label):
    """Validate email format if provided."""
    value = data.get(field, '').strip()
    if value and not re.match(r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$', value):
        return f'{label} is not a valid email address.'
    return None


def _check_phone_format(data, field, label):
    """Validate phone number format if provided."""
    value = data.get(field, '').strip()
    if value and not re.match(r'^[\d\s\+\-\(\)]{7,20}$', value):
        return f'{label} is not a valid phone number.'
    return None


def _check_date_format(data, field, label):
    """Validate date format (YYYY-MM-DD) if provided."""
    value = data.get(field, '').strip()
    if value:
        try:
            parsed = datetime.strptime(value, '%Y-%m-%d').date()
            # Sanity check: date shouldn't be too far in the past or future
            if parsed.year < 1900 or parsed > date.today().replace(year=date.today().year + 5):
                return f'{label} contains an unreasonable date.'
        except ValueError:
            return f'{label} must be in YYYY-MM-DD format.'
    return None


def _check_numeric(data, field, label, min_val=None, max_val=None):
    """Validate numeric field within range."""
    value = data.get(field, '')
    if not value and value != 0:
        return None  # Empty is OK (handled by required check)
    try:
        num = float(value)
        if min_val is not None and num < min_val:
            return f'{label} must be at least {min_val}.'
        if max_val is not None and num > max_val:
            return f'{label} must be at most {max_val}.'
    except (ValueError, TypeError):
        return f'{label} must be a valid number.'
    return None


def _check_no_script(data, field, label):
    """Check for script injection attempts."""
    value = data.get(field, '')
    if isinstance(value, str):
        lower = value.lower()
        if '<script' in lower or 'javascript:' in lower:
            return f'{label} contains invalid characters.'
    return None


# ═══════════════════════════════════════════════════════════════════════
#  MODEL-SPECIFIC VALIDATORS
# ═══════════════════════════════════════════════════════════════════════

def validate_student_data(data):
    """
    Validate student creation/update data.

    Args:
        data: dict-like (request.POST or dict)

    Returns:
        List of error messages (empty if valid)
    """
    errors = []

    checks = [
        _check_required(data, 'name', 'Student name'),
        _check_max_length(data, 'name', 'Student name', 200),
        _check_no_script(data, 'name', 'Student name'),
        _check_max_length(data, 'admission_number', 'Admission number', 50),
        _check_email_format(data, 'student_email', 'Student email'),
        _check_phone_format(data, 'parent_contact', 'Parent contact'),
        _check_phone_format(data, 'emergency_contact', 'Emergency contact'),
        _check_email_format(data, 'guardian_email', 'Guardian email'),
        _check_date_format(data, 'date_of_birth', 'Date of birth'),
        _check_max_length(data, 'student_address', 'Address', 500),
        _check_no_script(data, 'student_address', 'Address'),
        _check_no_script(data, 'notes', 'Notes'),
        _check_max_length(data, 'notes', 'Notes', 2000),
    ]

    # Gender validation
    gender = data.get('gender', '')
    if gender and gender not in ('M', 'F', 'O', ''):
        errors.append('Invalid gender selection.')

    # Blood group validation
    blood = data.get('blood_group', '')
    valid_groups = ('', 'A+', 'A-', 'B+', 'B-', 'O+', 'O-', 'AB+', 'AB-')
    if blood and blood not in valid_groups:
        errors.append('Invalid blood group.')

    # Status validation
    status = data.get('status', 'active')
    if status not in ('active', 'inactive'):
        errors.append('Invalid status.')

    errors.extend([e for e in checks if e])
    return errors


def validate_teacher_data(data):
    """Validate teacher creation/update data."""
    errors = []

    checks = [
        _check_required(data, 'name', 'Teacher name'),
        _check_max_length(data, 'name', 'Teacher name', 200),
        _check_no_script(data, 'name', 'Teacher name'),
        _check_required(data, 'email', 'Email'),
        _check_email_format(data, 'email', 'Email'),
        _check_phone_format(data, 'phone', 'Phone number'),
        _check_max_length(data, 'subject_specialization', 'Specialization', 100),
    ]

    errors.extend([e for e in checks if e])
    return errors


def validate_mark_data(data):
    """Validate marks entry data."""
    errors = []

    checks = [
        _check_required(data, 'exam_type', 'Exam type'),
        _check_numeric(data, 'marks_obtained', 'Marks obtained', min_val=0, max_val=1000),
        _check_numeric(data, 'total_marks', 'Total marks', min_val=1, max_val=1000),
        _check_no_script(data, 'remarks', 'Remarks'),
        _check_max_length(data, 'remarks', 'Remarks', 1000),
    ]

    # Cross-field validation
    try:
        obtained = float(data.get('marks_obtained', 0))
        total = float(data.get('total_marks', 1))
        if obtained > total:
            errors.append('Marks obtained cannot exceed total marks.')
    except (ValueError, TypeError):
        pass

    valid_types = ('unit_test', 'mid_term', 'final')
    exam_type = data.get('exam_type', '')
    if exam_type and exam_type not in valid_types:
        errors.append('Invalid exam type.')

    errors.extend([e for e in checks if e])
    return errors


def validate_class_data(data):
    """Validate class creation/update data."""
    errors = []

    checks = [
        _check_required(data, 'name', 'Class name'),
        _check_max_length(data, 'name', 'Class name', 50),
        _check_no_script(data, 'name', 'Class name'),
        _check_numeric(data, 'capacity', 'Capacity', min_val=1, max_val=200),
    ]

    errors.extend([e for e in checks if e])
    return errors


def validate_assignment_data(data):
    """Validate assignment creation data."""
    errors = []

    checks = [
        _check_required(data, 'title', 'Title'),
        _check_max_length(data, 'title', 'Title', 200),
        _check_no_script(data, 'title', 'Title'),
        _check_no_script(data, 'description', 'Description'),
        _check_max_length(data, 'description', 'Description', 5000),
        _check_required(data, 'due_date', 'Due date'),
        _check_date_format(data, 'due_date', 'Due date'),
    ]

    errors.extend([e for e in checks if e])
    return errors


def validate_announcement_data(data):
    """Validate announcement creation data."""
    errors = []

    checks = [
        _check_required(data, 'title', 'Title'),
        _check_max_length(data, 'title', 'Title', 200),
        _check_no_script(data, 'title', 'Title'),
        _check_required(data, 'message', 'Message'),
        _check_no_script(data, 'message', 'Message'),
        _check_max_length(data, 'message', 'Message', 10000),
    ]

    errors.extend([e for e in checks if e])
    return errors


def validate_file_upload(file_obj, allowed_extensions=None, max_size_mb=10):
    """
    Validate an uploaded file.

    Args:
        file_obj: Django UploadedFile
        allowed_extensions: tuple of allowed extensions (e.g., ('.csv', '.xlsx'))
        max_size_mb: Maximum file size in megabytes

    Returns:
        Error message string, or None if valid
    """
    if not file_obj:
        return None

    # Check file size
    max_bytes = max_size_mb * 1024 * 1024
    if file_obj.size > max_bytes:
        return f'File size exceeds {max_size_mb}MB limit.'

    # Check extension
    if allowed_extensions:
        name = file_obj.name.lower()
        if not any(name.endswith(ext) for ext in allowed_extensions):
            return f'File type not allowed. Accepted: {", ".join(allowed_extensions)}'

    # Check for dangerous filenames
    if '..' in file_obj.name or '/' in file_obj.name or '\\' in file_obj.name:
        return 'Invalid filename.'

    return None
