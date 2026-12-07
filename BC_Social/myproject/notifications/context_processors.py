from .services import counts_for

_EMPTY = {
    "message_unread_count": 0,
    "connection_request_count": 0,
    "rsvp_notice_count": 0,
    "admin_invite_count": 0,
    "club_chat_count": 0,
    "notification_count": 0,
}


def notification_counts(request):
    """Sidebar badges. Anonymous pages get zeros and do not query the database."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return dict(_EMPTY)
    return counts_for(user)
