"""
growth_event_views.py — Student Growth Timeline + Event Calendar with RSVP
"""

from datetime import date, datetime
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse

from .models import Student, Teacher, Class
from .security import sanitize_input

try:
    from .mongo_models import MongoMilestone, MongoEvent, MongoEventRSVP
    MONGO_OK = True
except Exception:
    MONGO_OK = False


def _school_id(request):
    return request.session.get('school_id', '')


def _user_info(request):
    uid, name, role = '', '', ''
    if request.user.is_authenticated:
        uid = str(request.user.id)
        name = request.user.get_full_name() or request.user.username
        try:
            role = request.user.profile.role
        except Exception:
            role = 'admin' if request.user.is_staff else ''
    else:
        uid = request.session.get('student_id', request.session.get('teacher_id', ''))
        name = request.session.get('user_name_session', '')
        role = request.session.get('user_role', '')
    return uid, name, role


MILESTONE_ICONS = {
    'academic': '📚', 'behaviour': '🌟', 'sports': '🏆',
    'arts': '🎨', 'leadership': '👑', 'attendance': '✅',
    'health': '💚', 'other': '⭐',
}


# ═══════════════════════════════════════════════════════════════════════
#  GROWTH TIMELINE
# ═══════════════════════════════════════════════════════════════════════

def growth_timeline(request, student_id):
    """View a student's full growth timeline."""
    school_id = _school_id(request)
    student = get_object_or_404(Student, id=student_id)
    milestones = []
    if MONGO_OK and school_id:
        try:
            milestones = list(MongoMilestone.objects.filter(
                school_id=school_id, student_id=str(student_id)
            ).order_by('-event_date'))
        except Exception:
            milestones = []

    if request.method == 'POST':
        action = request.POST.get('action', 'add')
        if action == 'add':
            category = request.POST.get('category', 'academic')
            milestone = MongoMilestone(
                school_id=school_id,
                student_id=str(student_id),
                title=sanitize_input(request.POST.get('title', '')),
                description=sanitize_input(request.POST.get('description', '')),
                category=category,
                icon=MILESTONE_ICONS.get(category, '⭐'),
                is_positive=request.POST.get('is_positive', 'true') == 'true',
                logged_by=request.user.get_full_name() or request.user.username
                if request.user.is_authenticated else 'Teacher',
                event_date=datetime.strptime(request.POST.get('event_date'), '%Y-%m-%d').date()
                if request.POST.get('event_date') else date.today(),
            )
            milestone.save()
            messages.success(request, 'Milestone added to timeline.')
            return redirect('growth_timeline', student_id=student_id)

        if action == 'delete':
            mid = request.POST.get('milestone_id')
            try:
                MongoMilestone.objects.get(id=mid, school_id=school_id).delete()
                messages.success(request, 'Milestone removed.')
            except Exception:
                pass
            return redirect('growth_timeline', student_id=student_id)

    positive = [m for m in milestones if m.is_positive]
    concerns = [m for m in milestones if not m.is_positive]
    by_category = {}
    for m in milestones:
        by_category.setdefault(m.category, []).append(m)

    return render(request, 'growth_timeline.html', {
        'student': student,
        'milestones': milestones,
        'positive': positive,
        'concerns': concerns,
        'by_category': by_category,
        'categories': list(MILESTONE_ICONS.keys()),
        'icons': MILESTONE_ICONS,
        'today': date.today().isoformat(),
    })


# ═══════════════════════════════════════════════════════════════════════
#  EVENT CALENDAR
# ═══════════════════════════════════════════════════════════════════════

def event_calendar(request):
    school_id = _school_id(request)
    uid, uname, urole = _user_info(request)
    month_str = request.GET.get('month', date.today().strftime('%Y-%m'))
    events = []
    upcoming = []

    if MONGO_OK and school_id:
        try:
            y, m = int(month_str[:4]), int(month_str[5:7])
            from calendar import monthrange
            last_day = monthrange(y, m)[1]
            month_start = date(y, m, 1)
            month_end = date(y, m, last_day)
            events = list(MongoEvent.objects.filter(
                school_id=school_id,
                event_date__gte=month_start,
                event_date__lte=month_end,
                is_published=True,
            ))
        except Exception:
            pass
        upcoming = list(MongoEvent.objects.filter(
            school_id=school_id,
            event_date__gte=date.today(),
            is_published=True,
        ).order_by('event_date')[:5])

    if request.method == 'POST':
        action = request.POST.get('action', 'create')

        if action == 'create':
            e_date_str = request.POST.get('event_date', '')
            e_end_str = request.POST.get('end_date', '')
            try:
                e_date = datetime.strptime(e_date_str, '%Y-%m-%d').date()
            except ValueError:
                e_date = date.today()
            e_end = None
            if e_end_str:
                try:
                    e_end = datetime.strptime(e_end_str, '%Y-%m-%d').date()
                except ValueError:
                    pass

            event = MongoEvent(
                school_id=school_id,
                title=sanitize_input(request.POST.get('title', '')),
                description=sanitize_input(request.POST.get('description', '')),
                event_type=request.POST.get('event_type', 'other'),
                event_date=e_date,
                end_date=e_end,
                start_time=request.POST.get('start_time', ''),
                end_time=request.POST.get('end_time', ''),
                venue=sanitize_input(request.POST.get('venue', '')),
                rsvp_required=request.POST.get('rsvp_required') == 'on',
                created_by=uname or request.user.username if request.user.is_authenticated else 'Admin',
            )
            event.save()
            messages.success(request, f'Event "{event.title}" created.')
            return redirect('event_calendar')

        if action == 'delete':
            event_id = request.POST.get('event_id')
            try:
                MongoEvent.objects.get(id=event_id, school_id=school_id).delete()
                messages.success(request, 'Event removed.')
            except Exception:
                pass
            return redirect('event_calendar')

        if action == 'rsvp':
            event_id = request.POST.get('event_id')
            response = request.POST.get('response', 'attending')
            guests = int(request.POST.get('guests', 0) or 0)
            note = sanitize_input(request.POST.get('note', ''))

            # Upsert RSVP
            if MONGO_OK:
                existing = MongoEventRSVP.objects.filter(event_id=event_id, user_id=uid).first()
                if existing:
                    existing.response = response
                    existing.guests = guests
                    existing.note = note
                    existing.save()
                else:
                    MongoEventRSVP(
                        school_id=school_id,
                        event_id=event_id,
                        user_id=uid,
                        user_name=uname,
                        user_role=urole,
                        response=response,
                        guests=guests,
                        note=note,
                    ).save()
            return JsonResponse({'ok': True})

    # Build calendar grid
    try:
        y, m = int(month_str[:4]), int(month_str[5:7])
    except Exception:
        y, m = date.today().year, date.today().month

    from calendar import monthcalendar, month_name
    weeks = monthcalendar(y, m)
    events_by_day = {}
    for e in events:
        events_by_day.setdefault(e.event_date.day, []).append(e)

    # RSVP counts per event
    rsvp_counts = {}
    if MONGO_OK:
        for e in events:
            rsvp_counts[str(e.id)] = {
                'attending': MongoEventRSVP.objects.filter(event_id=str(e.id), response='attending').count(),
                'not_attending': MongoEventRSVP.objects.filter(event_id=str(e.id), response='not_attending').count(),
            }

    # My RSVPs
    my_rsvps = {}
    if MONGO_OK and uid:
        for r in MongoEventRSVP.objects.filter(school_id=school_id, user_id=uid):
            my_rsvps[r.event_id] = r.response

    # Prev/next month
    prev_m = date(y, m, 1) - __import__('datetime').timedelta(days=1)
    next_m_day = date(y, m, 28) + __import__('datetime').timedelta(days=4)
    next_m = next_m_day.replace(day=1)

    return render(request, 'event_calendar.html', {
        'events': events,
        'events_by_day': events_by_day,
        'upcoming': upcoming,
        'weeks': weeks,
        'month_name': month_name[m],
        'year': y,
        'month': m,
        'current_month': month_str,
        'prev_month': prev_m.strftime('%Y-%m'),
        'next_month': next_m.strftime('%Y-%m'),
        'today': date.today(),
        'rsvp_counts': rsvp_counts,
        'my_rsvps': my_rsvps,
        'event_types': ['ptm', 'sports', 'cultural', 'trip', 'exam', 'holiday', 'meeting', 'workshop', 'other'],
        'is_admin': request.user.is_staff or urole in ('admin', 'teacher'),
    })


def event_detail(request, event_id):
    school_id = _school_id(request)
    if not MONGO_OK:
        messages.error(request, 'DB unavailable.')
        return redirect('event_calendar')
    try:
        event = MongoEvent.objects.get(id=event_id, school_id=school_id)
    except Exception:
        messages.error(request, 'Event not found.')
        return redirect('event_calendar')

    rsvps = list(MongoEventRSVP.objects.filter(event_id=event_id))
    attending = [r for r in rsvps if r.response == 'attending']
    not_attending = [r for r in rsvps if r.response == 'not_attending']
    maybe = [r for r in rsvps if r.response == 'maybe']

    return render(request, 'event_detail.html', {
        'event': event,
        'rsvps': rsvps,
        'attending': attending,
        'not_attending': not_attending,
        'maybe': maybe,
        'total_guests': sum(r.guests for r in attending),
    })
