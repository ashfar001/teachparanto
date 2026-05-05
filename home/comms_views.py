"""
comms_views.py — Communication System views for Aldra
=======================================================
Handles teacher↔student/parent messaging, broadcast announcements,
and targeted notifications.
"""

import json
import hashlib
from datetime import datetime
from django.shortcuts import render, redirect
from django.http import JsonResponse, StreamingHttpResponse
from django.contrib import messages as django_messages
from django.utils import timezone

from .models import Student, Teacher, Class, Notification
from .security import sanitize_input, require_role
from .validators import validate_announcement_data
from .audit import log_action
from . import notifications as notif_helpers

# Try to use MongoDB for messages
try:
    from .mongo_models import MongoMessage
    MONGO_MSG = True
except Exception:
    MONGO_MSG = False


# ═══════════════════════════════════════════════════════════════════════
#  MESSAGING — Teacher ↔ Student/Parent
# ═══════════════════════════════════════════════════════════════════════

def _get_user_info(request):
    """Extract current user info from session/auth."""
    info = {
        'id': '',
        'name': '',
        'role': '',
        'school_id': request.session.get('school_id', ''),
    }
    if hasattr(request, 'user') and request.user.is_authenticated:
        info['id'] = str(request.user.id)
        info['name'] = request.user.get_full_name() or request.user.username
        try:
            info['role'] = request.user.profile.role
        except Exception:
            info['role'] = 'admin' if request.user.is_staff else 'unknown'
    else:
        # School flow — use stable identifiers for thread matching
        # Teachers have staff_id, students have admission_number
        info['id'] = (
            request.session.get('staff_id')
            or request.session.get('admission_number')
            or request.session.get('user_id', 'anonymous')
        )
        info['name'] = request.session.get('user_name', '')
        info['role'] = request.session.get('user_role', '')
    return info


def _get_thread_id(user_a, user_b):
    """Generate a deterministic thread ID for two users."""
    pair = sorted([str(user_a), str(user_b)])
    return hashlib.md5(f"{pair[0]}:{pair[1]}".encode()).hexdigest()[:16]


def _get_thread_meta(thread_id, user_id):
    """Get unread count, last message, and last time for a thread."""
    unread = 0
    last_msg = ''
    last_time = None
    if MONGO_MSG:
        msgs = MongoMessage.objects.filter(thread_id=thread_id).order_by('-created_at')
        unread = msgs.filter(receiver_id=user_id, is_read=False).count()
        latest = msgs.first()
        if latest:
            last_msg = latest.content[:60]
            last_time = latest.created_at
    return unread, last_msg, last_time


def messages_inbox(request):
    """
    Messaging inbox — shows conversation threads.
    Teachers see student list. Students see teacher list.
    """
    user = _get_user_info(request)
    is_teacher = user['role'] in ('teacher', 'admin')
    school_id = user['school_id']

    # Build contact list
    contacts = []
    is_school_flow = bool(school_id)  # logged in via /login/ school flow

    if is_teacher:
        # Teachers see students
        if is_school_flow:
            # School flow → query MongoDB students
            try:
                from .mongo_models import MongoStudent
                mongo_students = MongoStudent.objects.filter(
                    school_id=school_id, is_active=True
                ).order_by('name')[:100]
                for s in mongo_students:
                    thread_id = _get_thread_id(user['id'], s.admission_number)
                    unread, last_msg, last_time = _get_thread_meta(thread_id, user['id'])
                    contacts.append({
                        'id': s.admission_number,
                        'name': s.name,
                        'class': s.student_class or '',
                        'thread_id': thread_id,
                        'unread': unread,
                        'last_message': last_msg,
                        'last_time': last_time,
                        'type': 'student',
                    })
            except Exception:
                pass
        else:
            # Django auth → query SQLite students
            students = Student.objects.filter(status='active').select_related('student_class').order_by('name')[:100]
            for s in students:
                thread_id = _get_thread_id(user['id'], s.admission_number)
                unread, last_msg, last_time = _get_thread_meta(thread_id, user['id'])
                contacts.append({
                    'id': s.admission_number,
                    'name': s.name,
                    'class': s.student_class.name if s.student_class else '',
                    'thread_id': thread_id,
                    'unread': unread,
                    'last_message': last_msg,
                    'last_time': last_time,
                    'type': 'student',
                })
    else:
        # Students see teachers
        if is_school_flow:
            # School flow → query MongoDB teachers
            try:
                from .mongo_models import MongoTeacher
                mongo_teachers = MongoTeacher.objects.filter(
                    school_id=school_id, is_active=True
                ).order_by('name')[:50]
                for t in mongo_teachers:
                    thread_id = _get_thread_id(user['id'], t.staff_id or str(t.id))
                    unread, last_msg, last_time = _get_thread_meta(thread_id, user['id'])
                    contacts.append({
                        'id': t.staff_id or str(t.id),
                        'name': t.name,
                        'class': t.department or '',
                        'thread_id': thread_id,
                        'unread': unread,
                        'last_message': last_msg,
                        'last_time': last_time,
                        'type': 'teacher',
                    })
            except Exception:
                pass
        else:
            # Django auth → query SQLite teachers
            teachers = Teacher.objects.all().order_by('name')[:50]
            for t in teachers:
                thread_id = _get_thread_id(user['id'], str(t.id))
                unread, last_msg, last_time = _get_thread_meta(thread_id, user['id'])
                contacts.append({
                    'id': str(t.id),
                    'name': t.name,
                    'class': t.subject_specialization or '',
                    'thread_id': thread_id,
                    'unread': unread,
                    'last_message': last_msg,
                    'last_time': last_time,
                    'type': 'teacher',
                })

    # Sort by unread first, then by last message time
    contacts.sort(key=lambda c: (-c['unread'], c['last_time'] or datetime.min), reverse=False)

    total_unread = sum(c['unread'] for c in contacts)

    from .models import Class as ClassModel
    classes = ClassModel.objects.all()

    context = {
        'contacts': contacts,
        'is_teacher': is_teacher,
        'user_info': user,
        'total_unread': total_unread,
        'classes': classes,
    }
    return render(request, 'messages_inbox.html', context)


def chat_view(request, thread_id):
    """Chat view for a specific conversation thread."""
    user = _get_user_info(request)
    is_teacher = user['role'] in ('teacher', 'admin')

    # Determine who we're chatting with from the URL param
    contact_name = request.GET.get('name', 'Unknown')
    contact_id = request.GET.get('contact', '')

    # Send message
    if request.method == 'POST':
        content = sanitize_input(request.POST.get('message', '').strip())
        if content and MONGO_MSG:
            MongoMessage(
                school_id=user['school_id'],
                sender_type=user['role'],
                sender_id=user['id'],
                sender_name=user['name'],
                receiver_id=contact_id,
                receiver_name=contact_name,
                content=content[:5000],
                thread_id=thread_id,
            ).save()

            log_action(request, 'create', 'message', thread_id,
                       {'to': contact_name, 'length': len(content)})

        elif content and not MONGO_MSG:
            django_messages.info(request, 'Message sent (MongoDB not configured for persistence).')

        # For AJAX
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'status': 'ok'})
        return redirect(f'/comms/chat/{thread_id}/?name={contact_name}&contact={contact_id}')

    # Load messages
    chat_messages = []
    if MONGO_MSG:
        msgs = MongoMessage.objects.filter(thread_id=thread_id).order_by('created_at')[:200]
        for m in msgs:
            chat_messages.append({
                'sender_name': m.sender_name,
                'sender_id': m.sender_id,
                'content': m.content,
                'time': m.created_at,
                'is_mine': m.sender_id == user['id'],
                'is_read': m.is_read,
            })

        # Mark as read
        MongoMessage.objects.filter(
            thread_id=thread_id,
            receiver_id=user['id'],
            is_read=False,
        ).update(is_read=True, read_at=timezone.now())

    context = {
        'thread_id': thread_id,
        'contact_name': contact_name,
        'contact_id': contact_id,
        'chat_messages': chat_messages,
        'user_info': user,
        'is_teacher': is_teacher,
    }
    return render(request, 'chat.html', context)


# ═══════════════════════════════════════════════════════════════════════
#  CHAT API — AJAX polling for new messages
# ═══════════════════════════════════════════════════════════════════════

def chat_messages_api(request, thread_id):
    """API endpoint for polling new messages in a chat thread."""
    user = _get_user_info(request)
    after = request.GET.get('after', '')  # ISO timestamp

    msgs = []
    if MONGO_MSG:
        qs = MongoMessage.objects.filter(thread_id=thread_id).order_by('created_at')
        if after:
            try:
                after_dt = datetime.fromisoformat(after)
                qs = qs.filter(created_at__gt=after_dt)
            except (ValueError, TypeError):
                pass

        for m in qs[:50]:
            msgs.append({
                'sender_name': m.sender_name,
                'sender_id': m.sender_id,
                'content': m.content,
                'time': m.created_at.isoformat() if m.created_at else '',
                'is_mine': m.sender_id == user['id'],
            })

        # Mark received messages as read
        MongoMessage.objects.filter(
            thread_id=thread_id,
            receiver_id=user['id'],
            is_read=False,
        ).update(is_read=True, read_at=timezone.now())

    return JsonResponse({'messages': msgs})


# ═══════════════════════════════════════════════════════════════════════
#  BROADCASTS — Targeted announcements
# ═══════════════════════════════════════════════════════════════════════

@require_role('admin', 'teacher')
def broadcast_view(request):
    """Send targeted broadcast to specific roles/classes."""
    user = _get_user_info(request)
    is_teacher = user['role'] in ('teacher', 'admin')
    # Allow Django staff users too
    if hasattr(request, 'user') and request.user.is_authenticated and request.user.is_staff:
        is_teacher = True

    if not is_teacher:
        django_messages.error(request, 'You do not have permission to send broadcasts.')
        return redirect('messages_inbox')

    classes = Class.objects.all()

    if request.method == 'POST':
        title = sanitize_input(request.POST.get('title', ''))
        message = sanitize_input(request.POST.get('message', ''))
        target = request.POST.get('target', 'all')  # 'all', 'teachers', 'students', or class_id
        
        errors = validate_announcement_data(request.POST)
        if errors:
            for e in errors:
                django_messages.error(request, e)
            return redirect('broadcast')

        # Determine notification targets
        if target == 'all':
            notif_helpers.notify('all', title, message,
                                category='general',
                                school_id=user['school_id'])
        elif target == 'teachers':
            notif_helpers.notify('teacher', title, message,
                                category='general',
                                school_id=user['school_id'])
        elif target == 'students':
            notif_helpers.notify('parent', title, message,
                                category='general',
                                school_id=user['school_id'])
        else:
            # Specific class
            notif_helpers.notify('parent', title, message,
                                category='academic',
                                school_id=user['school_id'])

        log_action(request, 'create', 'broadcast', '',
                   {'title': title, 'target': target})
        django_messages.success(request, f'Broadcast "{title}" sent to {target}!')
        return redirect('broadcast')

    # Get recent broadcasts
    recent = Notification.objects.filter(
        category__in=['general', 'academic'],
    ).order_by('-created_at')[:20]

    context = {
        'classes': classes,
        'recent_broadcasts': recent,
        'user_info': user,
    }
    return render(request, 'broadcast.html', context)
