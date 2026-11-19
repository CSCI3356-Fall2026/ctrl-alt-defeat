"""Forces students to finish their profile before using the rest of Eagle Bridge.

Critical Requirement 2: a student logging in for the first time must complete
their profile before reaching the home feed. Checking on every request (not just
at login) means the step can't be skipped by closing the tab or typing a URL.
"""
from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

from .navigation import remember_destination


class ProfileCompletionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self._must_finish_profile(request):
            if request.method == "GET":
                remember_destination(request, request.get_full_path(), replace=False)
            return redirect('profile')
        return self.get_response(request)

    def _must_finish_profile(self, request):
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated or user.is_staff:
            return False

        profile = getattr(user, 'profile', None)
        if profile is None or profile.is_complete:
            return False

        allowed = (
            reverse('profile'),
            reverse('logout'),
            reverse('google_login'),
            reverse('google_callback'),
            '/admin/',
            settings.STATIC_URL if settings.STATIC_URL.startswith('/') else '/' + settings.STATIC_URL,
            settings.MEDIA_URL,
        )
        return not request.path.startswith(allowed)
