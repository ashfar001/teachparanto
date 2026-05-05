"""
superadmin_views.py — Platform Super Admin Panel
=================================================
Only accessible to Django superusers (is_superuser=True).
Controls all schools, subscriptions, and platform-level billing.
"""

import csv
import io
from datetime import datetime, date, timedelta
from functools import wraps

from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.contrib.auth.models import User

from .security import sanitize_input

try:
    from .mongo_models import (
        School, SchoolProfile, SchoolPayment, SchoolPlan,
        MongoStudent, MongoTeacher, MongoMessage, MongoFeeCollection,
    )
    MONGO_OK = True
except Exception:
    MONGO_OK = False


# ── Auth guard ────────────────────────────────────────────────────────

def superadmin_required(view_fn):
    @wraps(view_fn)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_superuser):
            return redirect('superadmin_login')
        return view_fn(request, *args, **kwargs)
    return wrapper


# ── Login / Logout ────────────────────────────────────────────────────

def superadmin_login(request):
    if request.user.is_authenticated and request.user.is_superuser:
        return redirect('superadmin_dashboard')
    error = None
    if request.method == 'POST':
        username = request.POST.get('username', '')
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user and user.is_superuser:
            login(request, user)
            return redirect('superadmin_dashboard')
        error = 'Invalid credentials or insufficient privileges.'
    return render(request, 'superadmin/login.html', {'error': error})


def superadmin_logout(request):
    logout(request)
    return redirect('superadmin_login')


# ── Helpers ───────────────────────────────────────────────────────────

def _build_schools_info(limit=None):
    """Return enriched list of {school, profile, student_count, teacher_count, ...}."""
    if not MONGO_OK:
        return []
    schools_qs = list(School.objects.all())
    if limit:
        schools_qs = schools_qs[:limit]
    profiles = {p.school_code: p for p in SchoolProfile.objects.all()}
    payments = list(SchoolPayment.objects.all())

    result = []
    for s in schools_qs:
        profile = profiles.get(s.code)
        sc = MongoStudent.objects.filter(school_id=s.code).count()
        tc = MongoTeacher.objects.filter(school_id=s.code).count()
        paid_total = sum(p.amount for p in payments if p.school_code == s.code and p.status == 'paid')
        monthly = (profile.plan.monthly_amount or 0) if profile and profile.plan else 0
        months_active = 1
        if profile and profile.onboarded_at:
            months_active = max(1, (date.today() - profile.onboarded_at.date()).days // 30)
        expected = monthly * months_active
        rate = round(paid_total / expected * 100) if expected else 0

        # Onboarding score
        checklist = {
            'students': sc > 0,
            'teachers': tc > 0,
            'paid': paid_total > 0,
            'profile_complete': bool(profile and profile.city and profile.principal_name),
            'features_set': bool(profile and profile.plan and profile.plan.plan_type != 'trial'),
        }
        onboard_score = round(sum(checklist.values()) / len(checklist) * 100)

        result.append({
            'school': s,
            'profile': profile,
            'student_count': sc,
            'teacher_count': tc,
            'paid_total': paid_total,
            'expected_total': expected,
            'collection_rate': rate,
            'monthly_due': monthly,
            'payment_status': (profile.sub_status if profile else 'trial'),
            'onboard_score': onboard_score,
            'checklist': checklist,
        })
    return result


def _get_alert_schools():
    """Schools that are overdue or on trial > 30 days."""
    alerts = []
    if not MONGO_OK:
        return alerts
    cutoff = datetime.utcnow() - timedelta(days=30)
    for profile in SchoolProfile.objects.all():
        if profile.sub_status == 'overdue':
            alerts.append({'code': profile.school_code, 'reason': 'overdue', 'severity': 'red'})
        elif profile.sub_status == 'trial' and profile.onboarded_at and profile.onboarded_at < cutoff:
            alerts.append({'code': profile.school_code, 'reason': 'trial > 30 days', 'severity': 'yellow'})
    return alerts


# ── Dashboard ─────────────────────────────────────────────────────────

@superadmin_required
def superadmin_dashboard(request):
    stats = {
        'total_schools': 0, 'active_schools': 0, 'trial_schools': 0,
        'overdue_schools': 0, 'total_students': 0, 'total_teachers': 0,
        'mrr': 0.0, 'arr': 0.0,
        'collected_this_month': 0.0, 'pending_this_month': 0.0,
    }
    schools_info, recent_payments, by_type, by_status = [], [], {}, {}

    if MONGO_OK:
        stats['total_schools'] = School.objects.count()
        stats['active_schools'] = School.objects.filter(is_active=True).count()
        stats['total_students'] = MongoStudent.objects.count()
        stats['total_teachers'] = MongoTeacher.objects.count()

        this_month = datetime.utcnow().strftime('%Y-%m')
        payments_this_month = list(SchoolPayment.objects.filter(month=this_month))
        stats['collected_this_month'] = sum(p.amount for p in payments_this_month if p.status == 'paid')
        stats['pending_this_month'] = sum(p.amount for p in payments_this_month if p.status in ('pending', 'overdue'))

        profiles = list(SchoolProfile.objects.all())
        for p in profiles:
            s = p.sub_status or 'trial'
            by_status[s] = by_status.get(s, 0) + 1
            t = p.school_type or 'Other'
            by_type[t] = by_type.get(t, 0) + 1
            if p.plan and p.sub_status == 'active':
                stats['mrr'] += p.plan.monthly_amount or 0
        stats['arr'] = round(stats['mrr'] * 12, 2)
        stats['trial_schools'] = by_status.get('trial', 0)
        stats['overdue_schools'] = by_status.get('overdue', 0)

        recent_payments = list(SchoolPayment.objects.order_by('-created_at')[:10])
        schools_info = _build_schools_info(limit=15)

    alerts = _get_alert_schools()

    return render(request, 'superadmin/dashboard.html', {
        'stats': stats,
        'schools_info': schools_info,
        'recent_payments': recent_payments,
        'by_type': by_type,
        'by_status': by_status,
        'alerts': alerts,
    })


# ── School Management ─────────────────────────────────────────────────

@superadmin_required
def superadmin_schools(request):
    search = request.GET.get('q', '')
    type_filter = request.GET.get('type', '')
    status_filter = request.GET.get('status', '')

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'add_school':
            name = sanitize_input(request.POST.get('name', ''))
            code = sanitize_input(request.POST.get('code', '').upper().strip())
            password = request.POST.get('password', '')
            school_type = request.POST.get('school_type', 'CBSE')
            city = sanitize_input(request.POST.get('city', ''))
            state = sanitize_input(request.POST.get('state', ''))
            principal = sanitize_input(request.POST.get('principal_name', ''))
            phone = sanitize_input(request.POST.get('principal_phone', ''))
            plan_type = request.POST.get('plan_type', 'trial')
            monthly_amount = float(request.POST.get('monthly_amount', 0) or 0)
            max_students = int(request.POST.get('max_students', 200) or 200)

            if not name or not code or not password:
                messages.error(request, 'Name, code and password are required.')
                return redirect('superadmin_schools')
            if School.objects.filter(code=code).count():
                messages.error(request, f'School code "{code}" already exists.')
                return redirect('superadmin_schools')

            school = School(name=name, code=code, contact_phone=phone,
                            board=school_type if school_type in ['CBSE', 'ICSE', 'State', 'Other'] else 'Other')
            school.set_password(password)
            school.save()

            has_fee = school_type not in ['Government']
            has_ai = plan_type in ['premium', 'enterprise']
            has_transport = plan_type in ['premium', 'enterprise']

            plan = SchoolPlan(plan_type=plan_type, max_students=max_students,
                              monthly_amount=monthly_amount, has_fee_mgmt=has_fee,
                              has_ai=has_ai, has_transport=has_transport)
            profile = SchoolProfile(school_code=code, school_type=school_type,
                                    city=city, state=state, principal_name=principal,
                                    principal_phone=phone, plan=plan,
                                    sub_status='trial' if plan_type == 'trial' else 'active',
                                    onboarded_by=request.user.username)
            profile.save()
            messages.success(request, f'School "{name}" ({code}) added successfully.')
            return redirect('superadmin_schools')

        if action == 'toggle_active':
            school_code = request.POST.get('school_code')
            if school_code:
                try:
                    s = School.objects.get(code=school_code)
                    s.is_active = not s.is_active
                    s.save()
                    messages.success(request, f'School {school_code} {"activated" if s.is_active else "deactivated"}.')
                except Exception:
                    messages.error(request, 'School not found.')
            return redirect('superadmin_schools')

        if action == 'update_plan':
            school_code = request.POST.get('school_code')
            plan_type = request.POST.get('plan_type', 'basic')
            monthly_amount = float(request.POST.get('monthly_amount', 0) or 0)
            sub_status = request.POST.get('sub_status', 'active')
            notes = sanitize_input(request.POST.get('notes', ''))
            try:
                profile = SchoolProfile.objects.get(school_code=school_code)
                profile.plan.plan_type = plan_type
                profile.plan.monthly_amount = monthly_amount
                profile.plan.has_fee_mgmt = plan_type in ['basic', 'premium', 'enterprise']
                profile.plan.has_ai = plan_type in ['premium', 'enterprise']
                profile.plan.has_transport = plan_type in ['premium', 'enterprise']
                profile.sub_status = sub_status
                profile.notes = notes
                profile.save()
                messages.success(request, f'Plan updated for {school_code}.')
            except Exception:
                messages.error(request, 'Profile not found.')
            return redirect('superadmin_schools')

        if action == 'bulk_action':
            bulk_op = request.POST.get('bulk_op', '')
            selected = request.POST.getlist('selected_schools')
            if not selected:
                messages.error(request, 'No schools selected.')
                return redirect('superadmin_schools')

            if bulk_op in ('activate', 'deactivate'):
                target = bulk_op == 'activate'
                for code in selected:
                    try:
                        s = School.objects.get(code=code)
                        s.is_active = target
                        s.save()
                    except Exception:
                        pass
                messages.success(request, f'{len(selected)} school(s) {"activated" if target else "deactivated"}.')

            elif bulk_op == 'mark_overdue':
                for code in selected:
                    try:
                        p = SchoolProfile.objects.get(school_code=code)
                        p.sub_status = 'overdue'
                        p.save()
                    except Exception:
                        pass
                messages.success(request, f'{len(selected)} school(s) marked overdue.')

            elif bulk_op == 'export_csv':
                return _export_schools_csv(selected)

            return redirect('superadmin_schools')

    # List schools
    schools_data = []
    if MONGO_OK:
        all_info = _build_schools_info()
        for item in all_info:
            s, p = item['school'], item['profile']
            if search and search.lower() not in s.name.lower() and search.lower() not in s.code.lower():
                continue
            if type_filter and p and p.school_type != type_filter:
                continue
            if status_filter and p and p.sub_status != status_filter:
                continue
            schools_data.append(item)

    return render(request, 'superadmin/schools.html', {
        'schools_data': schools_data,
        'search': search,
        'type_filter': type_filter,
        'status_filter': status_filter,
        'plan_choices': ['trial', 'free', 'basic', 'premium', 'enterprise'],
        'type_choices': ['CBSE', 'ICSE', 'State', 'Government', 'International', 'Other'],
        'status_choices': ['trial', 'active', 'overdue', 'suspended', 'cancelled'],
    })


def _export_schools_csv(codes=None):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Code', 'Name', 'Type', 'City', 'State', 'Plan', 'Status',
                'Monthly ₹', 'Students', 'Teachers', 'Total Paid ₹',
                'Collection Rate %', 'Onboarded At', 'Last Login', 'Active'])
    profiles = {p.school_code: p for p in SchoolProfile.objects.all()}
    payments = list(SchoolPayment.objects.all())
    qs = School.objects.filter(code__in=codes) if codes else School.objects.all()
    for s in qs:
        p = profiles.get(s.code)
        sc = MongoStudent.objects.filter(school_id=s.code).count()
        tc = MongoTeacher.objects.filter(school_id=s.code).count()
        paid = sum(x.amount for x in payments if x.school_code == s.code and x.status == 'paid')
        monthly = (p.plan.monthly_amount or 0) if p and p.plan else 0
        months = max(1, (date.today() - p.onboarded_at.date()).days // 30) if p and p.onboarded_at else 1
        expected = monthly * months
        rate = round(paid / expected * 100) if expected else 0
        w.writerow([
            s.code, s.name,
            p.school_type if p else '', p.city if p else '', p.state if p else '',
            p.plan.plan_type if p and p.plan else '',
            p.sub_status if p else '',
            monthly, sc, tc, round(paid, 2), rate,
            p.onboarded_at.strftime('%Y-%m-%d') if p and p.onboarded_at else '',
            p.last_login_at.strftime('%Y-%m-%d') if p and p.last_login_at else '',
            'Yes' if s.is_active else 'No',
        ])
    buf.seek(0)
    resp = HttpResponse(buf.getvalue(), content_type='text/csv')
    resp['Content-Disposition'] = f'attachment; filename="schools_{date.today()}.csv"'
    return resp


# ── Export all schools ────────────────────────────────────────────────

@superadmin_required
def superadmin_export(request):
    if not MONGO_OK:
        messages.error(request, 'Database unavailable.')
        return redirect('superadmin_schools')
    return _export_schools_csv()


# ── Billing / Payments ────────────────────────────────────────────────

@superadmin_required
def superadmin_billing(request):
    month_filter = request.GET.get('month', datetime.utcnow().strftime('%Y-%m'))
    status_filter = request.GET.get('status', '')

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'record_payment':
            school_code = sanitize_input(request.POST.get('school_code', ''))
            amount = float(request.POST.get('amount', 0) or 0)
            month = request.POST.get('month', '')
            method = request.POST.get('payment_method', 'upi')
            ref = sanitize_input(request.POST.get('reference_no', ''))
            notes = sanitize_input(request.POST.get('notes', ''))
            pay_date_str = request.POST.get('payment_date', '')
            pay_date = None
            if pay_date_str:
                try:
                    pay_date = datetime.strptime(pay_date_str, '%Y-%m-%d').date()
                except ValueError:
                    pay_date = date.today()
            school_name = ''
            try:
                s = School.objects.get(code=school_code)
                school_name = s.name
            except Exception:
                pass

            SchoolPayment(school_code=school_code, school_name=school_name,
                          amount=amount, month=month,
                          payment_date=pay_date or date.today(),
                          payment_method=method, reference_no=ref,
                          status='paid', notes=notes,
                          recorded_by=request.user.username).save()
            try:
                profile = SchoolProfile.objects.get(school_code=school_code)
                profile.sub_status = 'active'
                profile.save()
            except Exception:
                pass
            messages.success(request, f'Payment of ₹{amount} recorded for {school_code}.')
            return redirect('superadmin_billing')

        if action == 'mark_overdue':
            school_code = request.POST.get('school_code')
            try:
                profile = SchoolProfile.objects.get(school_code=school_code)
                profile.sub_status = 'overdue'
                profile.save()
                messages.success(request, f'{school_code} marked as overdue.')
            except Exception:
                messages.error(request, 'Profile not found.')
            return redirect('superadmin_billing')

    payments, billing_summary = [], []
    if MONGO_OK:
        q = SchoolPayment.objects.filter(month=month_filter)
        if status_filter:
            q = q.filter(status=status_filter)
        payments = list(q.order_by('-created_at'))

        profiles = list(SchoolProfile.objects.filter(sub_status__in=['active', 'trial', 'overdue']))
        for profile in profiles:
            if not profile.plan:
                continue
            due = profile.plan.monthly_amount or 0
            if due == 0:
                continue
            paid = sum(p.amount for p in payments if p.school_code == profile.school_code and p.status == 'paid')
            try:
                s = School.objects.get(code=profile.school_code)
                school_name = s.name
            except Exception:
                school_name = profile.school_code
            billing_summary.append({
                'school_code': profile.school_code,
                'school_name': school_name,
                'due': due, 'paid': paid,
                'balance': round(due - paid, 2),
                'status': profile.sub_status,
                'plan': profile.plan.plan_type,
            })

    months = []
    d = date.today()
    for _ in range(12):
        months.append(d.strftime('%Y-%m'))
        d = d.replace(day=1) - timedelta(days=1)

    schools_list = list(School.objects.all()) if MONGO_OK else []

    return render(request, 'superadmin/billing.html', {
        'payments': payments, 'billing_summary': billing_summary,
        'month_filter': month_filter, 'status_filter': status_filter,
        'months': months, 'schools_list': schools_list,
        'total_collected': sum(p.amount for p in payments if p.status == 'paid'),
        'total_pending': sum(b['balance'] for b in billing_summary if b['balance'] > 0),
    })


# ── School Comparison ─────────────────────────────────────────────────

@superadmin_required
def superadmin_compare(request):
    if not MONGO_OK:
        messages.error(request, 'Database unavailable.')
        return redirect('superadmin_dashboard')
    data = _build_schools_info()
    data.sort(key=lambda x: x['paid_total'], reverse=True)
    return render(request, 'superadmin/compare.html', {'schools_data': data})


# ── School Detail + Full Edit ─────────────────────────────────────────

FEATURE_FLAGS = [
    ('has_fee_mgmt',   'Fee Management',     'Collect student fees, receipts, defaulter tracking'),
    ('has_lms',        'LMS / Assignments',  'Assignment creation, submissions, homework tracking'),
    ('has_transport',  'Transport / Bus',    'Bus routes, driver info, student allocation'),
    ('has_ai',         'AI Insights',        'Smart analytics, at-risk detection, predictions'),
    ('has_events',     'Event Calendar',     'School events, holidays, PTM with RSVP'),
    ('has_documents',  'Document Storage',   'TC, birth cert, Aadhaar, medical records'),
    ('has_comms',      'Messaging',          'Teacher ↔ parent/student chat threads'),
    ('has_reports',    'Advanced Reports',   'Charts, heatmaps, export to PDF/Excel'),
    ('has_timetable',  'Timetable',          'Class schedule, period management, substitution'),
    ('has_face_recog', 'Face Recognition',   'Automated attendance via camera (requires setup)'),
]


@superadmin_required
def superadmin_school_detail(request, school_code):
    if not MONGO_OK:
        messages.error(request, 'Database unavailable.')
        return redirect('superadmin_schools')
    try:
        school = School.objects.get(code=school_code)
    except Exception:
        messages.error(request, 'School not found.')
        return redirect('superadmin_schools')

    try:
        profile = SchoolProfile.objects.get(school_code=school_code)
    except Exception:
        profile = SchoolProfile(school_code=school_code, plan=SchoolPlan())
        profile.save()

    if request.method == 'POST':
        action = request.POST.get('action', '')

        if action == 'update_info':
            school.name = sanitize_input(request.POST.get('name', school.name))
            school.contact_phone = sanitize_input(request.POST.get('contact_phone', ''))
            school.contact_email = sanitize_input(request.POST.get('contact_email', ''))
            school.address = sanitize_input(request.POST.get('address', ''))
            board = request.POST.get('board', school.board)
            if board in ['CBSE', 'ICSE', 'State', 'Other']:
                school.board = board
            school.save()
            profile.school_type = request.POST.get('school_type', profile.school_type)
            profile.city = sanitize_input(request.POST.get('city', ''))
            profile.state = sanitize_input(request.POST.get('state', ''))
            profile.address = sanitize_input(request.POST.get('address', ''))
            profile.contact_email = sanitize_input(request.POST.get('contact_email', ''))
            profile.contact_phone = sanitize_input(request.POST.get('contact_phone', ''))
            profile.website = sanitize_input(request.POST.get('website', ''))
            profile.affiliation_no = sanitize_input(request.POST.get('affiliation_no', ''))
            yr = request.POST.get('established_year', '')
            profile.established_year = int(yr) if yr.isdigit() else None
            profile.principal_name = sanitize_input(request.POST.get('principal_name', ''))
            profile.principal_phone = sanitize_input(request.POST.get('principal_phone', ''))
            profile.principal_email = sanitize_input(request.POST.get('principal_email', ''))
            profile.is_demo = request.POST.get('is_demo') == 'on'
            profile.notes = sanitize_input(request.POST.get('notes', ''))
            profile.save()
            messages.success(request, 'School information updated.')
            return redirect('superadmin_school_detail', school_code=school_code)

        if action == 'reset_password':
            new_pw = request.POST.get('new_password', '')
            if len(new_pw) < 6:
                messages.error(request, 'Password must be at least 6 characters.')
            else:
                school.set_password(new_pw)
                school.save()
                messages.success(request, f'Password reset for {school_code}.')
            return redirect('superadmin_school_detail', school_code=school_code)

        if action == 'update_plan':
            if not profile.plan:
                profile.plan = SchoolPlan()
            profile.plan.plan_type = request.POST.get('plan_type', 'trial')
            profile.plan.monthly_amount = float(request.POST.get('monthly_amount', 0) or 0)
            profile.plan.max_students = int(request.POST.get('max_students', 200) or 200)
            profile.plan.max_teachers = int(request.POST.get('max_teachers', 30) or 30)
            profile.sub_status = request.POST.get('sub_status', 'trial')
            profile.save()
            messages.success(request, 'Plan updated.')
            return redirect('superadmin_school_detail', school_code=school_code)

        if action == 'update_features':
            if not profile.plan:
                profile.plan = SchoolPlan()
            for flag, _, _ in FEATURE_FLAGS:
                setattr(profile.plan, flag, request.POST.get(flag) == 'on')
            profile.save()
            messages.success(request, 'Features updated.')
            return redirect('superadmin_school_detail', school_code=school_code)

        if action == 'toggle_active':
            school.is_active = not school.is_active
            school.save()
            messages.success(request, f'School {"activated" if school.is_active else "deactivated"}.')
            return redirect('superadmin_school_detail', school_code=school_code)

    payments = list(SchoolPayment.objects.filter(school_code=school_code).order_by('-created_at')[:24])
    student_count = MongoStudent.objects.filter(school_id=school_code).count()
    teacher_count = MongoTeacher.objects.filter(school_id=school_code).count()
    msg_count = MongoMessage.objects.filter(school_id=school_code).count()

    # Fee stats
    fee_collections = list(MongoFeeCollection.objects.filter(school_id=school_code))
    fee_total = sum(f.amount_paid or 0 for f in fee_collections)
    fee_pending = sum(f.balance or 0 for f in fee_collections if (f.balance or 0) > 0)

    # 6-month payment chart
    payment_history = []
    d = date.today()
    for _ in range(6):
        m = d.strftime('%Y-%m')
        paid = sum(p.amount for p in payments if p.month == m and p.status == 'paid')
        payment_history.append({'month': m, 'paid': paid})
        d = d.replace(day=1) - timedelta(days=1)
    payment_history.reverse()

    total_paid_ever = sum(p.amount for p in payments if p.status == 'paid')
    months_active = max(1, (date.today() - profile.onboarded_at.date()).days // 30) if profile.onboarded_at else 1
    expected_total = (profile.plan.monthly_amount or 0) * months_active if profile.plan else 0
    collection_rate = round(total_paid_ever / expected_total * 100) if expected_total else 0

    # Onboarding checklist
    onboarding = [
        ('students', 'Students added', student_count > 0),
        ('teachers', 'Teachers added', teacher_count > 0),
        ('paid', 'First payment received', total_paid_ever > 0),
        ('profile', 'Profile complete', bool(profile.city and profile.principal_name)),
        ('plan', 'Plan configured', bool(profile.plan and profile.plan.plan_type != 'trial')),
        ('features', 'Features toggled', bool(profile.plan and any([
            profile.plan.has_fee_mgmt, profile.plan.has_lms, profile.plan.has_timetable
        ]))),
    ]
    onboard_score = round(sum(1 for _, _, v in onboarding if v) / len(onboarding) * 100)

    return render(request, 'superadmin/school_detail.html', {
        'school': school,
        'profile': profile,
        'payments': payments,
        'student_count': student_count,
        'teacher_count': teacher_count,
        'msg_count': msg_count,
        'fee_total': fee_total,
        'fee_pending': fee_pending,
        'payment_history': payment_history,
        'total_paid': total_paid_ever,
        'expected_total': expected_total,
        'collection_rate': collection_rate,
        'onboarding': onboarding,
        'onboard_score': onboard_score,
        'feature_flags': FEATURE_FLAGS,
        'plan_choices': ['trial', 'free', 'basic', 'premium', 'enterprise'],
        'status_choices': ['trial', 'active', 'overdue', 'suspended', 'cancelled'],
        'type_choices': ['CBSE', 'ICSE', 'State', 'Government', 'International', 'Other'],
        'board_choices': ['CBSE', 'ICSE', 'State', 'Other'],
    })


# ── Impersonate School ────────────────────────────────────────────────

@superadmin_required
def superadmin_impersonate(request, school_code):
    if not MONGO_OK:
        messages.error(request, 'Database unavailable.')
        return redirect('superadmin_school_detail', school_code=school_code)
    try:
        school = School.objects.get(code=school_code)
    except Exception:
        messages.error(request, 'School not found.')
        return redirect('superadmin_schools')

    request.session['school_id'] = str(school.id)
    request.session['school_name'] = school.name
    request.session['school_code'] = school.code
    request.session['impersonating_school'] = school_code
    request.session['impersonating_from'] = 'superadmin'
    messages.success(request, f'Now viewing as school: {school.name}. Click "End Impersonation" to return.')
    return redirect('home')


@superadmin_required
def superadmin_end_impersonate(request):
    for key in ('school_id', 'school_name', 'school_code', 'impersonating_school', 'impersonating_from'):
        request.session.pop(key, None)
    return redirect('superadmin_dashboard')
