"""
notifications.py — Notification helper utilities for Aldra
============================================================
Usage:
    from home.notifications import notify, get_unread_count, get_notifications

    # Create a notification
    notify('parent', 'Absent Today', 'Your child Rahul was marked absent.', 
           category='attendance', school_id='ALDRA001')

    # Get unread count
    count = get_unread_count(request)

    # Get notification list
    notifs = get_notifications(request, limit=20)
"""

from .models import Notification
from django.utils import timezone


def notify(recipient_role, title, message, category='general', action_url='',
           school_id='', user=None):
    """Create a notification record.
    
    Args:
        recipient_role: 'admin', 'teacher', 'parent', or 'all'
        title: Short notification title
        message: Full notification message
        category: 'urgent', 'attendance', 'academic', 'assignment', 'general', 'system'
        action_url: Optional URL to link to (e.g., '/attendance/')
        school_id: School identifier for multi-tenant scoping
        user: Optional Django User (for admin/teacher-specific notifications)
    """
    if recipient_role == 'all':
        # Create for each role
        for role in ['admin', 'teacher', 'parent']:
            Notification.objects.create(
                recipient_role=role,
                recipient_user=user,
                school_id=school_id,
                title=title,
                message=message,
                category=category,
                action_url=action_url,
            )
    else:
        Notification.objects.create(
            recipient_role=recipient_role,
            recipient_user=user,
            school_id=school_id,
            title=title,
            message=message,
            category=category,
            action_url=action_url,
        )


def get_unread_count(request):
    """Return unread notification count for the current user/role."""
    role = request.session.get('user_role', '')
    school_id = request.session.get('school_id', '')

    if not role:
        # Fallback for Django auth users
        if request.user.is_authenticated and request.user.is_staff:
            role = 'admin'
        else:
            return 0

    qs = Notification.objects.filter(recipient_role=role, is_read=False)
    if school_id:
        qs = qs.filter(school_id__in=[school_id, ''])  # School-specific + global
    return qs.count()


def get_notifications(request, limit=20, category=None):
    """Return notifications for the current user/role.
    
    Args:
        request: Django HttpRequest
        limit: Max notifications to return
        category: Optional filter by category
    
    Returns:
        QuerySet of Notification objects
    """
    role = request.session.get('user_role', '')
    school_id = request.session.get('school_id', '')

    if not role:
        if request.user.is_authenticated and request.user.is_staff:
            role = 'admin'
        else:
            return Notification.objects.none()

    qs = Notification.objects.filter(recipient_role=role)
    if school_id:
        qs = qs.filter(school_id__in=[school_id, ''])
    if category:
        qs = qs.filter(category=category)

    return qs[:limit]


def mark_read(notification_id):
    """Mark a single notification as read."""
    Notification.objects.filter(id=notification_id).update(is_read=True)


def mark_all_read(request):
    """Mark all notifications as read for the current user/role."""
    role = request.session.get('user_role', '')
    school_id = request.session.get('school_id', '')

    if not role:
        if request.user.is_authenticated and request.user.is_staff:
            role = 'admin'
        else:
            return 0

    qs = Notification.objects.filter(recipient_role=role, is_read=False)
    if school_id:
        qs = qs.filter(school_id__in=[school_id, ''])
    count = qs.count()
    qs.update(is_read=True)
    return count


# ─── Auto-trigger helpers ─────────────────────────────────────────────

def notify_student_absent(student_name, class_name, school_id=''):
    """Auto-called when a student is marked absent."""
    notify(
        'parent',
        f'{student_name} Absent Today',
        f'{student_name} from {class_name} was marked absent today.',
        category='attendance',
        action_url='/parent/dashboard/',
        school_id=school_id,
    )


def notify_new_assignment(assignment_title, subject_name, due_date, school_id=''):
    """Auto-called when a new assignment is created."""
    notify(
        'parent',
        f'New Assignment: {assignment_title}',
        f'New {subject_name} assignment "{assignment_title}" is due on {due_date}.',
        category='assignment',
        action_url='/assignments/',
        school_id=school_id,
    )


def notify_new_announcement(announcement_title, school_id=''):
    """Auto-called when a new announcement is posted."""
    notify(
        'all',
        f'📢 {announcement_title}',
        f'New school notice: {announcement_title}',
        category='general',
        action_url='/announcements/',
        school_id=school_id,
    )


def notify_low_attendance(student_name, attendance_pct, school_id=''):
    """Auto-called when a student's attendance drops below threshold."""
    notify(
        'admin',
        f'Low Attendance Alert',
        f'{student_name} attendance is at {attendance_pct}% (below 75% threshold).',
        category='urgent',
        action_url='/attendance/',
        school_id=school_id,
    )
    notify(
        'parent',
        f'Attendance Alert for {student_name}',
        f'{student_name} attendance has dropped to {attendance_pct}%. Please ensure regular attendance.',
        category='urgent',
        action_url='/parent/dashboard/',
        school_id=school_id,
    )


def notify_period_starting(teacher_name, subject_name, class_name, period_number, school_id=''):
    """Auto-called when a class period is about to start."""
    notify(
        'teacher',
        f'Class Starting: {subject_name}',
        f'Period {period_number} starting now — {subject_name} in {class_name}.',
        category='system',
        action_url='/timetable/',
        school_id=school_id,
    )
