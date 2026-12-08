from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from clubs.chat import club_chat_notices
from .services import (
    admin_invite_notices,
    connection_request_notices,
    mark_messages_read,
    mark_rsvps_seen,
    rsvp_notices,
    unread_conversations,
)


@login_required(login_url="home")
@require_http_methods(["GET"])
def index(request):
    # RSVPs are shown once here as "new", then cleared, the same way opening
    # a conversation clears its messages. The list is read before clearing.
    new_rsvps = list(rsvp_notices(request.user))
    mark_rsvps_seen(request.user)
    response = render(request, "notifications/index.html", {
        "unread_conversations": unread_conversations(request.user),
        "connection_requests": connection_request_notices(request.user),
        "rsvp_notices": new_rsvps,
        "admin_invites": admin_invite_notices(request.user),
        "club_chats": club_chat_notices(request.user),
    })
    return response


@login_required(login_url="home")
@require_POST
def mark_messages_read_view(request):
    mark_messages_read(request.user)
    return redirect("notifications:index")
