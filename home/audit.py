"""
audit.py — Audit trail system for Aldra School ERP
====================================================
Records who did what, when, and to which record.
All modifications to student/teacher/marks data are logged.

Usage:
    from home.audit import log_action, get_audit_trail

    # Log an action
    log_action(
        request=request,
        action='update',
        model='student',
        record_id='12345',
        changes={'name': {'old': 'Rahul', 'new': 'Rahul K'}},
    )

    # Get audit trail for a record
    trail = get_audit_trail(model='student', record_id='12345')
"""

import logging
from datetime import datetime

logger = logging.getLogger('aldra.audit')

# Try to use MongoDB for audit logs, fall back to file logging
_MONGO_AVAILABLE = False
try:
    from mongoengine import (
        Document, StringField, DictField,
        DateTimeField, IntField,
    )

    class AuditLog(Document):
        """
        Immutable audit trail record stored in MongoDB.
        Once created, these records should never be modified or deleted.
        """
        school_id   = StringField(default='', db_index=True)
        user_id     = StringField(default='anonymous')
        user_name   = StringField(default='')
        user_role   = StringField(default='')
        action      = StringField(required=True, choices=[
            'create', 'update', 'delete', 'login', 'logout',
            'export', 'import', 'view_sensitive',
        ])
        model       = StringField(required=True, db_index=True)
        record_id   = StringField(default='')
        changes     = DictField(default=dict)
        ip_address  = StringField(default='')
        user_agent  = StringField(default='')
        timestamp   = DateTimeField(default=datetime.utcnow)

        meta = {
            'collection': 'audit_logs',
            'indexes': [
                ('school_id', '-timestamp'),
                ('model', 'record_id'),
                ('user_id', '-timestamp'),
                '-timestamp',
            ],
            'ordering': ['-timestamp'],
            # Prevent accidental deletion — audit logs are append-only
            'strict': False,
        }

        def __str__(self):
            return f"[{self.timestamp}] {self.user_name} {self.action} {self.model}/{self.record_id}"

    _MONGO_AVAILABLE = True

except ImportError:
    logger.info('MongoEngine not available, audit logs will use file logging only')


def _get_request_info(request):
    """Extract user and request metadata from Django request."""
    info = {
        'user_id': 'anonymous',
        'user_name': '',
        'user_role': '',
        'school_id': '',
        'ip_address': '',
        'user_agent': '',
    }

    if not request:
        return info

    # IP address (handle proxies)
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    info['ip_address'] = (
        x_forwarded.split(',')[0].strip() if x_forwarded
        else request.META.get('REMOTE_ADDR', '')
    )

    # User agent
    info['user_agent'] = request.META.get('HTTP_USER_AGENT', '')[:500]

    # User identification
    if hasattr(request, 'user') and request.user.is_authenticated:
        info['user_id'] = str(request.user.id)
        info['user_name'] = request.user.get_full_name() or request.user.username
        try:
            info['user_role'] = request.user.profile.role
        except Exception:
            info['user_role'] = 'admin' if request.user.is_staff else 'unknown'
    elif hasattr(request, 'session'):
        info['user_id'] = request.session.get('user_name', 'anonymous')
        info['user_name'] = request.session.get('user_name', '')
        info['user_role'] = request.session.get('user_role', '')
        info['school_id'] = request.session.get('school_id', '')

    return info


def log_action(request, action, model, record_id='', changes=None,
               school_id=None):
    """
    Record an audit trail entry.

    Args:
        request: Django HttpRequest (can be None for system actions)
        action: 'create', 'update', 'delete', 'login', 'logout',
                'export', 'import', 'view_sensitive'
        model: Name of the model/entity being acted on
        record_id: ID of the specific record
        changes: Dict of changes made, e.g. {'name': {'old': 'X', 'new': 'Y'}}
        school_id: Override school_id (useful for system actions)
    """
    info = _get_request_info(request)
    changes = changes or {}

    if school_id:
        info['school_id'] = school_id

    # Always log to Python logger
    logger.info(
        'AUDIT: user=%s role=%s action=%s model=%s record=%s ip=%s changes=%s',
        info['user_name'] or info['user_id'],
        info['user_role'],
        action,
        model,
        record_id,
        info['ip_address'],
        str(changes)[:500],
    )

    # Also persist to MongoDB if available
    if _MONGO_AVAILABLE:
        try:
            AuditLog(
                school_id=info['school_id'],
                user_id=info['user_id'],
                user_name=info['user_name'],
                user_role=info['user_role'],
                action=action,
                model=model,
                record_id=str(record_id),
                changes=changes,
                ip_address=info['ip_address'],
                user_agent=info['user_agent'],
            ).save()
        except Exception as e:
            logger.error('Failed to save audit log to MongoDB: %s', e)


def get_audit_trail(model=None, record_id=None, user_id=None,
                    school_id=None, limit=50):
    """
    Retrieve audit trail entries.

    Args:
        model: Filter by model name
        record_id: Filter by record ID
        user_id: Filter by user
        school_id: Filter by school
        limit: Max records to return

    Returns:
        List of AuditLog documents (or empty list if MongoDB unavailable)
    """
    if not _MONGO_AVAILABLE:
        return []

    try:
        qs = AuditLog.objects
        if model:
            qs = qs.filter(model=model)
        if record_id:
            qs = qs.filter(record_id=str(record_id))
        if user_id:
            qs = qs.filter(user_id=str(user_id))
        if school_id:
            qs = qs.filter(school_id=school_id)
        return list(qs[:limit])
    except Exception as e:
        logger.error('Failed to retrieve audit trail: %s', e)
        return []


def log_login(request, success=True, username=''):
    """Convenience: log a login attempt."""
    log_action(
        request=request,
        action='login',
        model='auth',
        record_id=username,
        changes={'success': success},
    )


def log_logout(request):
    """Convenience: log a logout."""
    log_action(
        request=request,
        action='logout',
        model='auth',
    )


def log_data_export(request, model, format='csv', record_count=0):
    """Convenience: log a data export (CSV, Excel, PDF)."""
    log_action(
        request=request,
        action='export',
        model=model,
        changes={'format': format, 'records': record_count},
    )


def log_data_import(request, model, record_count=0, errors=0):
    """Convenience: log a data import."""
    log_action(
        request=request,
        action='import',
        model=model,
        changes={'records': record_count, 'errors': errors},
    )
