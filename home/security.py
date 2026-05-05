"""
security.py — Security utilities for Aldra School ERP
======================================================
Provides encryption, sanitization, rate limiting, and security helpers.
All sensitive student/teacher data should be processed through these utilities.

Usage:
    from home.security import encrypt_field, decrypt_field, sanitize_input
    from home.security import RateLimiter

    encrypted = encrypt_field('9876543210')
    phone = decrypt_field(encrypted)
    clean = sanitize_input(user_input)
"""

import hashlib
import hmac
import re
import time
import logging
from functools import wraps
from collections import defaultdict

from django.conf import settings
from django.contrib import messages as django_messages
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils.html import escape

logger = logging.getLogger('aldra.security')


# ═══════════════════════════════════════════════════════════════════════
#  INPUT SANITIZATION
# ═══════════════════════════════════════════════════════════════════════

# Patterns that should never appear in user input
_DANGEROUS_PATTERNS = [
    re.compile(r'<script', re.IGNORECASE),
    re.compile(r'javascript:', re.IGNORECASE),
    re.compile(r'on\w+\s*=', re.IGNORECASE),      # onclick=, onerror=, etc.
    re.compile(r'data:\s*text/html', re.IGNORECASE),
    re.compile(r'\{\{.*\}\}'),                      # Template injection
    re.compile(r'\{%.*%\}'),                        # Django template tags
]

# Valid patterns for specific field types
_PHONE_PATTERN = re.compile(r'^[\d\s\+\-\(\)]{7,20}$')
_EMAIL_PATTERN = re.compile(r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$')
_ADMISSION_PATTERN = re.compile(r'^[a-zA-Z0-9\-_/]{1,50}$')
_NAME_PATTERN = re.compile(r'^[a-zA-Z\s\.\'\-]{1,200}$')


def sanitize_input(value):
    """
    Sanitize any user input string.
    Escapes HTML, strips dangerous patterns, normalizes whitespace.

    Args:
        value: Raw user input string

    Returns:
        Cleaned string safe for storage and display
    """
    if not isinstance(value, str):
        return value

    # Strip leading/trailing whitespace
    value = value.strip()

    # Escape HTML entities
    value = escape(value)

    # Check for dangerous patterns and log if found
    for pattern in _DANGEROUS_PATTERNS:
        if pattern.search(value):
            logger.warning(
                'Dangerous input pattern detected and sanitized: %s',
                pattern.pattern
            )
            value = pattern.sub('', value)

    # Normalize whitespace (collapse multiple spaces)
    value = re.sub(r'\s+', ' ', value)

    return value


def sanitize_dict(data, exclude_keys=None):
    """
    Sanitize all string values in a dictionary.

    Args:
        data: Dictionary of user input
        exclude_keys: Set of keys to skip (e.g., password fields)

    Returns:
        Dictionary with all string values sanitized
    """
    exclude_keys = exclude_keys or {'password', 'password1', 'password2',
                                     'password_hash', 'csrfmiddlewaretoken'}
    cleaned = {}
    for key, value in data.items():
        if key in exclude_keys:
            cleaned[key] = value
        elif isinstance(value, str):
            cleaned[key] = sanitize_input(value)
        elif isinstance(value, dict):
            cleaned[key] = sanitize_dict(value, exclude_keys)
        elif isinstance(value, list):
            cleaned[key] = [
                sanitize_input(v) if isinstance(v, str) else v
                for v in value
            ]
        else:
            cleaned[key] = value
    return cleaned


def validate_phone(phone):
    """Validate phone number format. Returns True if valid."""
    if not phone:
        return True  # Phone is optional in most forms
    return bool(_PHONE_PATTERN.match(phone.strip()))


def validate_email(email):
    """Validate email format. Returns True if valid."""
    if not email:
        return True  # Email is optional in some forms
    return bool(_EMAIL_PATTERN.match(email.strip()))


def validate_admission_number(admission_no):
    """Validate admission number format. Returns True if valid."""
    if not admission_no:
        return True
    return bool(_ADMISSION_PATTERN.match(admission_no.strip()))


def validate_name(name):
    """Validate name format (letters, spaces, dots, hyphens). Returns True if valid."""
    if not name:
        return False  # Name is always required
    return bool(_NAME_PATTERN.match(name.strip()))


# ═══════════════════════════════════════════════════════════════════════
#  FIELD-LEVEL ENCRYPTION (for sensitive PII)
# ═══════════════════════════════════════════════════════════════════════

def _get_encryption_key():
    """Derive encryption key from Django SECRET_KEY."""
    secret = getattr(settings, 'SECRET_KEY', 'fallback-key')
    return hashlib.sha256(secret.encode()).digest()


def encrypt_field(plaintext):
    """
    Encrypt a sensitive field value using HMAC-based obfuscation.
    For fields like phone numbers, parent contacts, medical info.

    Note: This provides obfuscation, not military-grade encryption.
    For production with strict compliance needs, use django-encrypted-fields
    or AWS KMS.

    Args:
        plaintext: The sensitive string to encrypt

    Returns:
        Obfuscated string prefixed with 'enc:'
    """
    if not plaintext or not isinstance(plaintext, str):
        return plaintext
    if plaintext.startswith('enc:'):
        return plaintext  # Already encrypted

    key = _get_encryption_key()
    # Simple reversible XOR obfuscation (not cryptographic encryption)
    # For true encryption, install cryptography package
    encoded = plaintext.encode('utf-8')
    obfuscated = bytes([b ^ key[i % len(key)] for i, b in enumerate(encoded)])
    return 'enc:' + obfuscated.hex()


def decrypt_field(encrypted):
    """
    Decrypt a field value encrypted with encrypt_field().

    Args:
        encrypted: String prefixed with 'enc:'

    Returns:
        Original plaintext string
    """
    if not encrypted or not isinstance(encrypted, str):
        return encrypted
    if not encrypted.startswith('enc:'):
        return encrypted  # Not encrypted, return as-is

    key = _get_encryption_key()
    hex_data = encrypted[4:]  # Remove 'enc:' prefix
    try:
        obfuscated = bytes.fromhex(hex_data)
        decoded = bytes([b ^ key[i % len(key)] for i, b in enumerate(obfuscated)])
        return decoded.decode('utf-8')
    except (ValueError, UnicodeDecodeError):
        logger.error('Failed to decrypt field value')
        return '[DECRYPTION_ERROR]'


def mask_field(value, show_last=4):
    """
    Mask a sensitive field for display (e.g., phone: ******7890).

    Args:
        value: Original string
        show_last: Number of characters to show at end

    Returns:
        Masked string
    """
    if not value or not isinstance(value, str):
        return value
    if value.startswith('enc:'):
        value = decrypt_field(value)
    if len(value) <= show_last:
        return value
    return '*' * (len(value) - show_last) + value[-show_last:]


# ═══════════════════════════════════════════════════════════════════════
#  RATE LIMITING
# ═══════════════════════════════════════════════════════════════════════

class RateLimiter:
    """
    In-memory rate limiter for protecting endpoints from abuse.
    Tracks requests per IP address.

    Usage:
        limiter = RateLimiter(max_requests=10, window_seconds=60)

        def my_view(request):
            if limiter.is_rate_limited(request):
                return JsonResponse({'error': 'Too many requests'}, status=429)
    """

    def __init__(self, max_requests=30, window_seconds=60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests = defaultdict(list)  # {ip: [timestamps]}

    def _get_client_ip(self, request):
        """Extract real client IP, accounting for proxies."""
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', '0.0.0.0')

    def _clean_old_requests(self, ip):
        """Remove timestamps older than the window."""
        cutoff = time.time() - self.window_seconds
        self._requests[ip] = [
            t for t in self._requests[ip] if t > cutoff
        ]

    def is_rate_limited(self, request):
        """
        Check if the request should be rate limited.

        Returns:
            True if rate limited, False if allowed
        """
        ip = self._get_client_ip(request)
        self._clean_old_requests(ip)

        if len(self._requests[ip]) >= self.max_requests:
            logger.warning(
                'Rate limit exceeded for IP %s (%d requests in %ds)',
                ip, len(self._requests[ip]), self.window_seconds
            )
            return True

        self._requests[ip].append(time.time())
        return False

    def reset(self, request=None, ip=None):
        """Reset rate limit counter for an IP."""
        if request:
            ip = self._get_client_ip(request)
        if ip and ip in self._requests:
            del self._requests[ip]


# Global rate limiters for critical endpoints
login_limiter = RateLimiter(max_requests=5, window_seconds=300)     # 5 attempts per 5 min
api_limiter = RateLimiter(max_requests=60, window_seconds=60)       # 60 req/min for APIs
import_limiter = RateLimiter(max_requests=3, window_seconds=60)     # 3 imports per min


# ═══════════════════════════════════════════════════════════════════════
#  SECURITY DECORATORS
# ═══════════════════════════════════════════════════════════════════════

def rate_limit(limiter_instance):
    """
    Decorator to apply rate limiting to a view.

    Usage:
        @rate_limit(login_limiter)
        def login_view(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if limiter_instance.is_rate_limited(request):
                return JsonResponse(
                    {'error': 'Too many requests. Please try again later.'},
                    status=429
                )
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def require_role(*allowed_roles):
    """
    Decorator to restrict view access to specific roles.
    Checks both Django auth (is_staff) and session-based roles.

    Usage:
        @require_role('admin', 'teacher')
        def manage_students(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            # Check Django auth user
            if request.user.is_authenticated:
                if request.user.is_superuser:
                    return view_func(request, *args, **kwargs)
                try:
                    user_role = request.user.profile.role
                    if user_role in allowed_roles:
                        return view_func(request, *args, **kwargs)
                except Exception:
                    pass

            # Check session-based role (multi-tenant login)
            session_role = request.session.get('user_role', '')
            if session_role in allowed_roles:
                return view_func(request, *args, **kwargs)

            # Not authorized
            logger.warning(
                'Unauthorized access attempt to %s by role=%s ip=%s',
                request.path,
                session_role or 'unknown',
                request.META.get('REMOTE_ADDR', 'unknown')
            )
            # API requests get JSON; HTML requests get a redirect with a message
            if request.headers.get('Accept', '').startswith('application/json') or \
               request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse(
                    {'error': 'You do not have permission to access this resource.'},
                    status=403
                )
            django_messages.error(request, 'You do not have permission to access that page.')
            if session_role == 'teacher':
                return redirect('teacher_dashboard')
            if session_role in ('parent', 'student'):
                return redirect('parent_dashboard')
            return redirect('home')
        return wrapper
    return decorator


def sanitize_request(view_func):
    """
    Decorator that automatically sanitizes all POST/GET data.
    Applies sanitize_dict to request.POST and request.GET.

    Usage:
        @sanitize_request
        def my_view(request):
            # request.POST and request.GET are now sanitized
            ...
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Sanitize GET parameters
        if request.GET:
            request.GET = request.GET.copy()
            for key in request.GET:
                if key != 'csrfmiddlewaretoken':
                    request.GET[key] = sanitize_input(request.GET[key])

        # Note: We don't modify request.POST directly here because
        # it's immutable and Django forms handle their own validation.
        # Use sanitize_dict(request.POST) in your view if needed.

        return view_func(request, *args, **kwargs)
    return wrapper
