"""
doc_views.py — Document Management for Aldra
==============================================
Handles upload, listing, verification, and download of student/teacher documents.
Uses MongoDocument for metadata and Django's file system for storage.
"""

import os
from django.shortcuts import render, redirect
from django.http import FileResponse, Http404
from django.contrib import messages

from .models import Student, Teacher
from .security import sanitize_input
from .utils import generate_unique_filename
from .audit import log_action

try:
    from .mongo_models import MongoDocument
    MONGO_OK = True
except Exception:
    MONGO_OK = False

ALLOWED_MIME = {
    'application/pdf', 'image/jpeg', 'image/png', 'image/webp',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}
MAX_SIZE = 10 * 1024 * 1024  # 10 MB

DOC_TYPE_LABELS = {
    'tc': 'Transfer Certificate',
    'birth_cert': 'Birth Certificate',
    'medical': 'Medical Record',
    'report_card': 'Report Card',
    'photo': 'Photo',
    'aadhar': 'Aadhaar Card',
    'marksheet': 'Marksheet',
    'certificate': 'Certificate',
    'other': 'Other',
}


def _school_id(request):
    return request.session.get('school_id', '')


def _save_file(uploaded_file, school_id, owner_id):
    """Save uploaded file to uploads/documents/<school>/<owner>/."""
    from django.conf import settings
    upload_dir = os.path.join(settings.MEDIA_ROOT, 'documents', str(school_id), str(owner_id))
    os.makedirs(upload_dir, exist_ok=True)
    filename = generate_unique_filename(uploaded_file.name)
    filepath = os.path.join(upload_dir, filename)
    with open(filepath, 'wb+') as dest:
        for chunk in uploaded_file.chunks():
            dest.write(chunk)
    # Return URL-style path relative to MEDIA_ROOT
    return f'documents/{school_id}/{owner_id}/{filename}', filename


# ── Document List & Upload ─────────────────────────────────────────────

def documents_view(request):
    school_id = _school_id(request)
    owner_type = request.GET.get('type', 'student')  # student | teacher
    owner_id = request.GET.get('owner_id', '')
    doc_type_filter = request.GET.get('doc_type', '')

    students = Student.objects.filter(status='active').select_related('student_class')
    teachers = Teacher.objects.all()
    documents = []

    if MONGO_OK and school_id:
        q = MongoDocument.objects.filter(school_id=school_id)
        if owner_id:
            q = q.filter(owner_id=owner_id)
        if doc_type_filter:
            q = q.filter(doc_type=doc_type_filter)
        documents = list(q.order_by('-created_at'))

    if request.method == 'POST':
        action = request.POST.get('action', 'upload')

        if action == 'upload':
            if not MONGO_OK:
                messages.error(request, 'Database unavailable.')
                return redirect('documents')

            f = request.FILES.get('document_file')
            if not f:
                messages.error(request, 'No file selected.')
                return redirect('documents')
            if f.size > MAX_SIZE:
                messages.error(request, 'File too large (max 10 MB).')
                return redirect('documents')

            o_type = sanitize_input(request.POST.get('owner_type', 'student'))
            o_id = sanitize_input(request.POST.get('owner_id', ''))
            d_type = sanitize_input(request.POST.get('doc_type', 'other'))

            file_url, filename = _save_file(f, school_id, o_id)
            doc = MongoDocument(
                school_id=school_id,
                owner_type=o_type,
                owner_id=o_id,
                doc_type=d_type,
                filename=filename,
                file_url=file_url,
                file_size=f.size,
                mime_type=f.content_type,
                uploaded_by=str(request.user.id) if request.user.is_authenticated else '',
            )
            doc.save()
            log_action(request, 'create', 'document', str(doc.id), {'doc_type': d_type, 'owner': o_id})
            messages.success(request, f'Document "{filename}" uploaded.')
            return redirect(f'/documents/?owner_id={o_id}&type={o_type}')

        if action == 'verify':
            doc_id = request.POST.get('doc_id')
            if MONGO_OK and doc_id:
                try:
                    doc = MongoDocument.objects.get(id=doc_id, school_id=school_id)
                    doc.is_verified = True
                    doc.verified_by = str(request.user.id) if request.user.is_authenticated else 'admin'
                    doc.save()
                    messages.success(request, 'Document verified.')
                except Exception:
                    messages.error(request, 'Document not found.')
            return redirect('documents')

        if action == 'delete':
            doc_id = request.POST.get('doc_id')
            if MONGO_OK and doc_id:
                try:
                    doc = MongoDocument.objects.get(id=doc_id, school_id=school_id)
                    # Delete physical file
                    from django.conf import settings
                    fp = os.path.join(settings.MEDIA_ROOT, doc.file_url)
                    if os.path.exists(fp):
                        os.remove(fp)
                    doc.delete()
                    messages.success(request, 'Document deleted.')
                except Exception:
                    messages.error(request, 'Document not found.')
            return redirect('documents')

    # Enrich documents with labels
    docs_display = []
    for d in documents:
        owner_name = ''
        if d.owner_type == 'student':
            try:
                s = Student.objects.get(id=int(d.owner_id))
                owner_name = s.name
            except Exception:
                owner_name = f'Student #{d.owner_id}'
        else:
            try:
                t = Teacher.objects.get(id=int(d.owner_id))
                owner_name = t.name
            except Exception:
                owner_name = f'Teacher #{d.owner_id}'
        docs_display.append({
            'doc': d,
            'owner_name': owner_name,
            'type_label': DOC_TYPE_LABELS.get(d.doc_type, d.doc_type),
        })

    return render(request, 'documents.html', {
        'documents': docs_display,
        'students': students,
        'teachers': teachers,
        'doc_types': DOC_TYPE_LABELS,
        'owner_type': owner_type,
        'selected_owner': owner_id,
        'doc_type_filter': doc_type_filter,
    })


def document_download(request, doc_id):
    school_id = _school_id(request)
    if not MONGO_OK:
        raise Http404
    try:
        doc = MongoDocument.objects.get(id=doc_id, school_id=school_id)
    except Exception:
        raise Http404

    from django.conf import settings
    filepath = os.path.join(settings.MEDIA_ROOT, doc.file_url)
    if not os.path.exists(filepath):
        raise Http404

    log_action(request, 'view_sensitive', 'document', doc_id, {'filename': doc.filename})
    response = FileResponse(open(filepath, 'rb'), as_attachment=True, filename=doc.filename)
    return response
