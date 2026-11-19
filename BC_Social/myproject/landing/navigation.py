from urllib.parse import urlsplit

from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

RETURN_KEY = "post_login_next"


def safe_destination(request, value):
    if not value or not value.startswith("/") or value.startswith("//"):
        return None
    if not url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return None
    if urlsplit(value).path in {reverse(name) for name in ("home", "profile", "google_login", "google_callback", "logout")}:
        return None
    return value


def remember_destination(request, value=None, *, replace=True):
    target = safe_destination(request, value if value is not None else request.GET.get("next"))
    if target and (replace or RETURN_KEY not in request.session):
        # Keep the original task through both Google sign-in and profile completion.
        request.session[RETURN_KEY] = target


def consume_destination(request):
    return safe_destination(request, request.session.pop(RETURN_KEY, None))
