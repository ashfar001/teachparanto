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
        '/static/',
        settings.STATIC_URL,
        settings.MEDIA_URL,
        '/admin/',
        '/api/',
        '/api/',
    ]

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Allow if already authenticated
        if request.user.is_authenticated:
            return self.get_response(request)

        path = request.path
        # Allow if path starts with any exempt prefix
        for prefix in self.EXEMPT_URLS:
            if prefix and path.startswith(prefix):
                return self.get_response(request)

        # Otherwise redirect to login with next
        login_url = '/accounts/login/'
        return redirect(f"{login_url}?next={request.path}")
