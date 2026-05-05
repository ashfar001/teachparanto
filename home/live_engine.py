"""
live_engine.py — Real-time school state computation.

get_live_state(school_code) → dict
    Computes the current period, active classes, teacher assignments,
    and attendance window status for a school right now.

emit(school_code, event, payload, audience)
    Pushes an event to all connected WebSocket clients for that school.

tick(school_code)
    Called every 60 s by APScheduler. Computes state and emits if changed.
"""

from datetime import datetime, timedelta
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


# ── Emit helper ───────────────────────────────────────────────────────

def emit(school_code, event_type, payload, audience='all'):
    """Push an event to connected clients. Safe to call from any view."""
    if not school_code:
        return
    try:
        layer = get_channel_layer()
        groups = [f"school_{school_code}_all"]
        if audience != 'all':
            groups = [f"school_{school_code}_{audience}"]

        message = {
            'type': 'school_event',
            'payload': {'event': event_type, **payload},
        }
        for group in groups:
            async_to_sync(layer.group_send)(group, message)
    except Exception:
        pass  # Never let WebSocket errors break normal views


# ── Live state computation ────────────────────────────────────────────

def get_live_state(school_code):
    """
    Returns a dict describing the current moment in the school day.
    Uses SQLite TimetableEntry / Period — no MongoDB needed.
    """
    from .models import Period, TimetableEntry, Attendance, Class

    now = datetime.now()
    now_time = now.time()
    today_day = now.weekday()   # 0=Mon … 5=Sat

    all_periods = list(Period.objects.order_by('number'))
    state = {
        'school_code': school_code,
        'timestamp': now.isoformat(),
        'period_state': 'NO_SCHOOL',   # NO_SCHOOL | BREAK | CLASS_ACTIVE | BETWEEN
        'current_period': None,
        'next_period': None,
        'active_classes': [],          # list of {class_name, subject, teacher}
        'attendance_window_open': False,
        'minutes_remaining': 0,
        'next_starts_in': 0,
    }

    current_p = next_p = None
    for p in all_periods:
        if p.start_time <= now_time <= p.end_time:
            current_p = p
        elif p.start_time > now_time and next_p is None:
            next_p = p

    if current_p:
        end_dt = datetime.combine(now.date(), current_p.end_time)
        minutes_remaining = max(0, int((end_dt - now).total_seconds() / 60))

        if current_p.is_break:
            state['period_state'] = 'BREAK'
            state['current_period'] = {
                'number': current_p.number,
                'label': current_p.label or 'Break',
                'start': current_p.start_time.strftime('%H:%M'),
                'end': current_p.end_time.strftime('%H:%M'),
            }
        else:
            # Attendance window: first 15 min of the period
            start_dt = datetime.combine(now.date(), current_p.start_time)
            mins_into = int((now - start_dt).total_seconds() / 60)

            entries = TimetableEntry.objects.filter(
                day=today_day, period=current_p
            ).select_related('class_room', 'subject', 'teacher')

            active_classes = []
            for e in entries:
                total_students = e.class_room.students.filter(status='active').count()
                marked = Attendance.objects.filter(
                    student__student_class=e.class_room, date=now.date()
                ).count()
                active_classes.append({
                    'class_name': e.class_room.name,
                    'class_id': e.class_room.id,
                    'subject': e.subject.name,
                    'teacher': e.teacher.name,
                    'teacher_id': e.teacher.id,
                    'total_students': total_students,
                    'marked': marked,
                    'attendance_done': marked >= total_students and total_students > 0,
                })

            state['period_state'] = 'CLASS_ACTIVE'
            state['current_period'] = {
                'number': current_p.number,
                'start': current_p.start_time.strftime('%H:%M'),
                'end': current_p.end_time.strftime('%H:%M'),
            }
            state['active_classes'] = active_classes
            state['attendance_window_open'] = mins_into <= 15
            state['minutes_remaining'] = minutes_remaining

    elif next_p:
        start_dt = datetime.combine(now.date(), next_p.start_time)
        mins_until = max(0, int((start_dt - now).total_seconds() / 60))
        state['period_state'] = 'BETWEEN'
        state['next_period'] = {
            'number': next_p.number,
            'label': next_p.label if next_p.is_break else f'Period {next_p.number}',
            'start': next_p.start_time.strftime('%H:%M'),
        }
        state['next_starts_in'] = mins_until

    if next_p and not current_p:
        pass  # already handled above
    elif next_p:
        start_dt = datetime.combine(now.date(), next_p.start_time)
        state['next_period'] = {
            'number': next_p.number,
            'label': next_p.label if next_p.is_break else f'Period {next_p.number}',
            'start': next_p.start_time.strftime('%H:%M'),
        }
        state['next_starts_in'] = max(0, int((start_dt - now).total_seconds() / 60))

    return state


# ── Scheduler tick ────────────────────────────────────────────────────

_last_period_state = {}   # school_code → last period_state string

def tick():
    """
    Called every 60 s by APScheduler.
    Recomputes live state for every active school and pushes WebSocket
    events when something changes (period starts, ends, etc.).
    """
    try:
        from .mongo_models import School
        schools = list(School.objects.filter(is_active=True).only('code'))
    except Exception:
        return

    for school in schools:
        code = school.code
        try:
            state = get_live_state(code)
            new_ps = state['period_state']
            old_ps = _last_period_state.get(code)

            # Push full state every tick so dashboards stay in sync
            emit(code, 'LIVE_STATE', state)

            # Emit named events on transitions
            if old_ps != new_ps:
                if new_ps == 'CLASS_ACTIVE':
                    emit(code, 'CLASS_STARTED', {
                        'period': state['current_period'],
                        'active_classes': state['active_classes'],
                        'attendance_window_open': True,
                    }, audience='teacher')
                    emit(code, 'CLASS_STARTED', {
                        'period': state['current_period'],
                    }, audience='admin')
                elif new_ps == 'BREAK':
                    emit(code, 'BREAK_STARTED', {
                        'label': state['current_period']['label'],
                    })
                elif old_ps == 'CLASS_ACTIVE':
                    emit(code, 'CLASS_ENDED', {
                        'next_period': state.get('next_period'),
                    })

                _last_period_state[code] = new_ps

            # Warn teachers when attendance window is about to close
            if new_ps == 'CLASS_ACTIVE' and state['minutes_remaining'] == 10:
                for cls in state['active_classes']:
                    if not cls['attendance_done']:
                        emit(code, 'ATTENDANCE_REMINDER', {
                            'class_name': cls['class_name'],
                            'subject': cls['subject'],
                            'teacher_id': cls['teacher_id'],
                            'message': f"Attendance not yet marked for {cls['class_name']} — 10 min left!",
                        }, audience='teacher')

        except Exception:
            continue
