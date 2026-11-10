from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from marketplace.models import Listing

from . import services
from .models import Connection


def _back(request):
    """Return to the page the button was on (only within this site)."""
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect("connections:index")


def _active_user(pk):
    return get_object_or_404(get_user_model(), pk=pk, is_active=True)


@login_required(login_url="home")
def index(request):
    """Connections home: requests to answer, requests sent, current connections, and search."""
    query = request.GET.get("q", "").strip()
    people = (
        get_user_model().objects.filter(is_active=True, is_staff=False)
        .exclude(pk=request.user.pk)
        .order_by("first_name", "last_name")
    )
    if query:
        people = people.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    else:
        # No search yet: suggest students you aren't connected with.
        people = people.exclude(pk__in=services.connections_of(request.user).values("pk"))
    results = [
        {"person": person, "status": services.status_between(request.user, person)}
        for person in people[:20]
    ]

    return render(request, "connections/index.html", {
        "incoming": services.incoming_requests(request.user),
        "outgoing": services.outgoing_requests(request.user),
        "connections": services.connections_of(request.user).order_by("first_name", "last_name"),
        "query": query,
        "results": results,
    })


@login_required(login_url="home")
@require_POST
def send_request(request, user_id):
    other = _active_user(user_id)
    listing = None
    listing_id = request.POST.get("listing", "")
    if listing_id.isdigit():
        listing = Listing.objects.filter(pk=int(listing_id), seller=other).first()
    try:
        connection = services.send_request(
            request.user, other, listing=listing, note=request.POST.get("note", ""),
        )
    except services.ConnectionRuleError as error:
        messages.error(request, str(error))
        return _back(request)

    name = other.get_full_name() or other.username
    if connection.status == Connection.Status.ACCEPTED:
        messages.success(request, f"You're connected with {name}. You can message them now.")
    else:
        messages.success(request, f"Connection request sent to {name}.")
    return _back(request)


def _answer(request, pk, action, done_message):
    connection = get_object_or_404(Connection, pk=pk)
    try:
        action(connection, request.user)
    except services.ConnectionRuleError as error:
        messages.error(request, str(error))
    else:
        other = connection.other_user(request.user)
        messages.success(request, done_message.format(name=other.get_full_name() or other.username))
    return _back(request)


@login_required(login_url="home")
@require_POST
def accept(request, pk):
    return _answer(request, pk, services.accept_request, "You're now connected with {name}.")


@login_required(login_url="home")
@require_POST
def decline(request, pk):
    return _answer(request, pk, services.decline_request, "Request from {name} declined.")


@login_required(login_url="home")
@require_POST
def cancel(request, pk):
    return _answer(request, pk, services.cancel_request, "Request to {name} cancelled.")


@login_required(login_url="home")
@require_POST
def remove(request, user_id):
    other = _active_user(user_id)
    if services.remove_connection(request.user, other):
        messages.success(request, f"You're no longer connected with {other.get_full_name() or other.username}.")
    return _back(request)
