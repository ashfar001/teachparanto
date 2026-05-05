"""
context_processors.py — Auto-inject session data into every template
=====================================================================
Add 'home.context_processors.school_context' to settings.py TEMPLATES.
"""

from home.notifications import get_unread_count


def school_context(request):
    """Inject school/session data + notification count into every template."""
    current_student_id = None
    if request.session.get('admission_number', ''):
        try:
            from home.utils import get_session_student
            student = get_session_student(
                request,
                create=request.session.get('user_role') in ('parent', 'student'),
            )
            current_student_id = student.id if student else None
        except Exception:
            current_student_id = None

    return {
        'school_name': request.session.get('school_name', ''),
        'user_role': request.session.get('user_role', ''),
        'user_name_session': request.session.get('user_name', ''),
        'school_id': request.session.get('school_id', ''),
        'current_student_id': current_student_id,
        'unread_notifications': get_unread_count(request),
    }
