"""
fee_views.py — School Fee Management
=====================================
School admins define fee structures, record collections, and track defaulters.
"""

from datetime import date, datetime
from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.contrib import messages

from .models import Student, Class
from .security import sanitize_input
from .audit import log_action

try:
    from .mongo_models import MongoFeeStructure, MongoFeeCollection, FeeComponent
    MONGO_OK = True
except Exception:
    MONGO_OK = False


def _school_id(request):
    return request.session.get('school_id', '')


def _require_admin_or_staff(request):
    """Return a redirect response if the current user is a parent/student, else None."""
    role = request.session.get('user_role', '')
    if role in ('parent', 'student') and not request.user.is_staff:
        from django.contrib import messages as msg
        msg.error(request, 'Fee management is restricted to school administrators.')
        return redirect('parent_dashboard')
    return None


def _next_receipt_no(school_id):
    count = MongoFeeCollection.objects.filter(school_id=school_id).count()
    return f"RCP-{school_id[:4].upper()}-{count + 1001:04d}"


# ── Fee Dashboard ─────────────────────────────────────────────────────

def fee_dashboard(request):
    role = request.session.get('user_role', '')
    is_parent_view = role in ('parent', 'student')
    school_id = _school_id(request)
    structures = []
    collections = []
    stats = {'total_due': 0, 'total_collected': 0, 'total_pending': 0, 'defaulters': 0}

    if MONGO_OK and school_id:
        try:
            structures = list(MongoFeeStructure.objects.filter(school_id=school_id, is_active=True))
            collections = list(MongoFeeCollection.objects.filter(school_id=school_id))
            stats['total_due'] = sum(c.amount_due for c in collections)
            stats['total_collected'] = sum(c.amount_paid for c in collections)
            stats['total_pending'] = round(stats['total_due'] - stats['total_collected'], 2)
            stats['defaulters'] = MongoFeeCollection.objects.filter(
                school_id=school_id, status__in=['overdue', 'pending']
            ).count()
        except Exception:
            structures = []
            collections = []

    return render(request, 'fees/dashboard.html', {
        'structures': structures,
        'stats': stats,
        'outstanding': stats['total_pending'] if is_parent_view else None,
        'paid_percent': round((stats['total_collected'] / stats['total_due'] * 100) if stats['total_due'] else 100),
        'total_paid': stats['total_collected'],
        'total_fee': stats['total_due'],
        'payments': collections,
        'balance_status': 'paid' if not stats['total_pending'] else 'due',
        'balance_label': 'All Paid' if not stats['total_pending'] else 'Due',
        'academic_year': f"{date.today().year}-{date.today().year + 1}",
        'recent_collections': sorted(collections, key=lambda c: c.created_at, reverse=True)[:10],
    })


# ── Fee Structures ────────────────────────────────────────────────────

def fee_structures(request):
    guard = _require_admin_or_staff(request)
    if guard:
        return guard
    school_id = _school_id(request)
    classes = Class.objects.all()
    structures = []

    if MONGO_OK and school_id:
        structures = list(MongoFeeStructure.objects.filter(school_id=school_id))

    if request.method == 'POST':
        action = request.POST.get('action', 'create')

        if action == 'create':
            names = request.POST.getlist('component_name')
            amounts = request.POST.getlist('component_amount')
            components = []
            for n, a in zip(names, amounts):
                if n.strip() and a:
                    components.append(FeeComponent(
                        name=sanitize_input(n),
                        amount=float(a),
                        is_optional='optional' in request.POST.getlist('component_optional'),
                    ))
            struct = MongoFeeStructure(
                school_id=school_id,
                name=sanitize_input(request.POST.get('name', '')),
                class_name=sanitize_input(request.POST.get('class_name', '')),
                academic_year=sanitize_input(request.POST.get('academic_year', '')),
                term=request.POST.get('term', 'annual'),
                components=components,
                due_date=datetime.strptime(request.POST.get('due_date'), '%Y-%m-%d').date()
                if request.POST.get('due_date') else None,
            )
            struct.save()
            log_action(request, 'create', 'fee_structure', str(struct.id), {'name': struct.name})
            messages.success(request, f'Fee structure "{struct.name}" created.')
            return redirect('fee_structures')

        if action == 'delete':
            sid = request.POST.get('structure_id')
            try:
                MongoFeeStructure.objects.get(id=sid, school_id=school_id).delete()
                messages.success(request, 'Structure deleted.')
            except Exception:
                messages.error(request, 'Not found.')
            return redirect('fee_structures')

    return render(request, 'fees/structures.html', {
        'structures': structures,
        'classes': classes,
        'current_year': f"{date.today().year}-{date.today().year + 1}",
    })


# ── Fee Collection ────────────────────────────────────────────────────

def fee_collection(request):
    guard = _require_admin_or_staff(request)
    if guard:
        return guard
    school_id = _school_id(request)
    students = Student.objects.filter(status='active').select_related('student_class')
    structures = list(MongoFeeStructure.objects.filter(school_id=school_id, is_active=True)) if MONGO_OK and school_id else []
    class_filter = request.GET.get('class_filter', '')
    status_filter = request.GET.get('status_filter', '')

    if request.method == 'POST':
        action = request.POST.get('action', 'collect')

        if action == 'collect':
            student_id = request.POST.get('student_id')
            structure_id = request.POST.get('structure_id')
            amount_paid = float(request.POST.get('amount_paid', 0) or 0)
            discount = float(request.POST.get('discount', 0) or 0)
            fine = float(request.POST.get('fine', 0) or 0)
            method = request.POST.get('payment_method', 'cash')
            remarks = sanitize_input(request.POST.get('remarks', ''))

            try:
                student = Student.objects.get(id=int(student_id))
            except Exception:
                messages.error(request, 'Student not found.')
                return redirect('fee_collection')

            amount_due = 0
            struct = None
            if structure_id:
                try:
                    struct = MongoFeeStructure.objects.get(id=structure_id)
                    amount_due = struct.total_amount
                except Exception:
                    pass
            if not amount_due:
                amount_due = float(request.POST.get('amount_due', 0) or 0)

            balance = amount_due - amount_paid - discount + fine
            if balance <= 0.01:
                status = 'paid'
            elif amount_paid > 0:
                status = 'partial'
            else:
                status = 'pending'

            receipt_no = _next_receipt_no(school_id)
            col = MongoFeeCollection(
                school_id=school_id,
                student_id=str(student.id),
                student_name=student.name,
                student_class=student.student_class.name if student.student_class else '',
                fee_structure_id=structure_id or '',
                amount_due=amount_due,
                amount_paid=amount_paid,
                discount=discount,
                fine=fine,
                term=struct.term if struct else '',
                academic_year=struct.academic_year if struct else str(date.today().year),
                payment_date=date.today(),
                payment_method=method,
                receipt_no=receipt_no,
                status=status,
                remarks=remarks,
                collected_by=request.user.username if request.user.is_authenticated else 'admin',
            )
            col.save()
            log_action(request, 'create', 'fee_collection', str(col.id), {
                'student': student.name, 'amount': amount_paid, 'receipt': receipt_no
            })
            messages.success(request, f'Fee collected. Receipt: {receipt_no}')
            return redirect('fee_collection')

    # Build collections list
    collections = []
    if MONGO_OK and school_id:
        q = MongoFeeCollection.objects.filter(school_id=school_id)
        if class_filter:
            q = q.filter(student_class=class_filter)
        if status_filter:
            q = q.filter(status=status_filter)
        collections = list(q.order_by('-created_at')[:100])

    classes = Class.objects.all()
    return render(request, 'fees/collection.html', {
        'students': students,
        'structures': structures,
        'collections': collections,
        'classes': classes,
        'class_filter': class_filter,
        'status_filter': status_filter,
    })


# ── Defaulters Report ─────────────────────────────────────────────────

def fee_defaulters(request):
    guard = _require_admin_or_staff(request)
    if guard:
        return guard
    school_id = _school_id(request)
    defaulters = []
    if MONGO_OK and school_id:
        records = MongoFeeCollection.objects.filter(
            school_id=school_id, status__in=['pending', 'overdue', 'partial']
        ).order_by('-amount_due')
        defaulters = list(records)
    return render(request, 'fees/defaulters.html', {
        'defaulters': defaulters,
        'total_outstanding': sum(d.balance for d in defaulters),
    })


# ── Receipt PDF ───────────────────────────────────────────────────────

def fee_receipt(request, collection_id):
    school_id = _school_id(request)
    if not MONGO_OK:
        return HttpResponse('DB unavailable', status=503)
    try:
        col = MongoFeeCollection.objects.get(id=collection_id, school_id=school_id)
    except Exception:
        return HttpResponse('Not found', status=404)

    from reportlab.lib.pagesizes import A5
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    import io

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A5, topMargin=20, bottomMargin=20, leftMargin=30, rightMargin=30)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph('<b>FEE RECEIPT</b>', styles['Title']))
    story.append(Spacer(1, 8))
    story.append(Paragraph(f'Receipt No: <b>{col.receipt_no}</b>', styles['Normal']))
    story.append(Paragraph(f'Date: {col.payment_date}', styles['Normal']))
    story.append(Spacer(1, 8))

    data = [
        ['Student', col.student_name],
        ['Class', col.student_class or '—'],
        ['Academic Year', col.academic_year or '—'],
        ['Term', col.term or '—'],
        ['Amount Due', f'Rs. {col.amount_due:.2f}'],
        ['Discount', f'Rs. {col.discount:.2f}'],
        ['Fine', f'Rs. {col.fine:.2f}'],
        ['Amount Paid', f'Rs. {col.amount_paid:.2f}'],
        ['Balance', f'Rs. {col.balance:.2f}'],
        ['Payment Method', col.payment_method.title()],
        ['Status', col.status.title()],
    ]
    t = Table(data, colWidths=[120, 200])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f3f4f6')),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
        ('BACKGROUND', (0, 7), (-1, 7), colors.HexColor('#dcfce7')),
    ]))
    story.append(t)

    if col.remarks:
        story.append(Spacer(1, 8))
        story.append(Paragraph(f'Remarks: {col.remarks}', styles['Normal']))

    story.append(Spacer(1, 20))
    story.append(Paragraph('Authorised Signature: ___________________', styles['Normal']))

    doc.build(story)
    buf.seek(0)
    resp = HttpResponse(buf.read(), content_type='application/pdf')
    resp['Content-Disposition'] = f'inline; filename="receipt_{col.receipt_no}.pdf"'
    return resp
