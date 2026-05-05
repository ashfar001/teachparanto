from django.shortcuts import redirect
from django.conf import settings


class LoginRequiredMiddleware:
    """Middleware that requires a user to be authenticated to view any page except
    for a configured list of excluded paths (login, register, static, media, admin).

    Add 'home.middleware.LoginRequiredMiddleware' to MIDDLEWARE in settings.py
    after AuthenticationMiddleware.
    """

    EXEMPT_URLS = [
        '/accounts/login/',
        '/accounts/register/',
        '/accounts/logout/',
        '/signup/',
        '/welcome/',
        '/login/',
        '/login/role/',
        '/login/student/',
        '/login/teacher/',
        '/login/admin/',
        '/logout/',
        '/static/',
        settings.STATIC_URL,
        settings.MEDIA_URL,
        '/admin/',
        '/api/',
    ]

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Allow if Django user is authenticated (admin)
        if request.user.is_authenticated:
            return self.get_response(request)

        # Allow if logged in via school session (student/teacher)
        if request.session.get('user_role') and request.session.get('school_id'):
            return self.get_response(request)

        path = request.path
        # Allow if path starts with any exempt prefix
        for prefix in self.EXEMPT_URLS:
            if prefix and path.startswith(prefix):
                return self.get_response(request)

        # Otherwise redirect to the onboarding screen
        return redirect('/welcome/')


class SecurityHeadersMiddleware:
    """
    Adds additional security headers to every HTTP response.
    Add 'home.middleware.SecurityHeadersMiddleware' to MIDDLEWARE in settings.py.

    Headers added:
    - Content-Security-Policy: restricts resource loading sources
    - Permissions-Policy: disables unnecessary browser features
    - Referrer-Policy: controls referrer information sent
    - Cache-Control: prevents caching of sensitive pages
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Content Security Policy — allow inline styles/scripts for existing templates
        # and CDN resources (Chart.js, Google Fonts, etc.)
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' "
            "https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
            "style-src 'self' 'unsafe-inline' "
            "https://fonts.googleapis.com https://cdn.jsdelivr.net; "
            "font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net; "
            "img-src 'self' data: blob: https:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
        )
        response['Content-Security-Policy'] = csp

        # Disable browser features we don't need
        response['Permissions-Policy'] = (
            'geolocation=(), microphone=(), payment=(), usb=()'
        )

        # Control referrer info
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'

        # Prevent caching of authenticated pages
        if request.user.is_authenticated or request.session.get('user_role'):
            response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response['Pragma'] = 'no-cache'

        return response
