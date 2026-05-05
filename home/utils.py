"""
utils.py — Shared utility functions for Aldra School ERP
=========================================================
Common helpers used across views, avoiding code duplication.
"""

import uuid
import os
from datetime import datetime
from django.conf import settings


def generate_unique_filename(original_name, prefix=''):
    """
    Generate a unique filename preserving the extension.
    Prevents file overwrites and path traversal attacks.

    Args:
        original_name: Original uploaded filename
        prefix: Optional prefix (e.g., 'student_photo')

    Returns:
        Safe unique filename like 'student_photo_a1b2c3d4.jpg'
    """
    # Sanitize — only keep the extension
    ext = os.path.splitext(original_name)[1].lower()
    # Whitelist safe extensions
    safe_extensions = {
        '.jpg', '.jpeg', '.png', '.gif', '.webp',
        '.pdf', '.doc', '.docx', '.xls', '.xlsx',
        '.csv', '.txt', '.zip',
    }
    if ext not in safe_extensions:
        ext = '.bin'

    unique_id = uuid.uuid4().hex[:8]
    timestamp = datetime.now().strftime('%Y%m%d')

    if prefix:
        return f"{prefix}_{timestamp}_{unique_id}{ext}"
    return f"{timestamp}_{unique_id}{ext}"


def get_school_upload_path(school_id, subfolder=''):
    """
    Get the upload directory path for a school's files.
    Creates the directory if it doesn't exist.

    Args:
        school_id: School identifier
        subfolder: Optional subfolder (e.g., 'photos', 'documents')

    Returns:
        Absolute path to the upload directory
    """
    path = os.path.join(
        settings.MEDIA_ROOT,
        'schools',
        str(school_id),
        subfolder,
    )
    os.makedirs(path, exist_ok=True)
    return path


def get_school_id_from_request(request):
    """
    Extract school_id from request (session or user profile).

    Returns:
        school_id string or empty string
    """
    # Check session first (multi-tenant login)
    school_id = request.session.get('school_id', '')
    if school_id:
        return school_id

    # Check if admin user has a linked school
    if hasattr(request, 'user') and request.user.is_authenticated:
        return 'admin'

    return ''


def get_session_student(request, create=False):
    """
    Return the local Student row for a tenant student session.
    If create=True, create a lightweight local row so ID-based pages
    such as report card, health card, and growth timeline can open.
    """
    admission_number = request.session.get('admission_number', '')
    if not admission_number:
        return None

    try:
        from home.models import Student, Class
    except Exception:
        return None

    student = Student.objects.filter(admission_number=admission_number).select_related('student_class').first()
    if student or not create:
        return student

    class_name = request.session.get('student_class') or 'Class 8 - A'
    class_obj, _ = Class.objects.get_or_create(
        name=class_name,
        defaults={
            'grade': class_name,
            'academic_year': f"{datetime.now().year}-{datetime.now().year + 1}",
        },
    )
    return Student.objects.create(
        name=request.session.get('user_name', 'Student'),
        admission_number=admission_number,
        roll_no=request.session.get('roll_no') or '1',
        student_class=class_obj,
        status='active',
    )


def paginate_queryset(queryset, page, per_page=25):
    """
    Simple pagination helper for MongoDB querysets.

    Args:
        queryset: MongoEngine queryset
        page: Page number (1-indexed)
        per_page: Items per page

    Returns:
        dict with items, page, total_pages, has_next, has_prev
    """
    try:
        page = max(1, int(page))
    except (ValueError, TypeError):
        page = 1

    total = queryset.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)

    offset = (page - 1) * per_page
    items = list(queryset.skip(offset).limit(per_page))

    return {
        'items': items,
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': total_pages,
        'has_next': page < total_pages,
        'has_prev': page > 1,
    }


def calculate_grade(percentage):
    """
    Calculate letter grade from percentage.
    Standard Indian grading system.

    Args:
        percentage: float 0-100

    Returns:
        Grade string (e.g., 'A+', 'B', 'F')
    """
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
    elif percentage >= 40:
        return 'D'
    else:
        return 'F'
