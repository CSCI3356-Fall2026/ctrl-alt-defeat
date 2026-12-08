"""In-app notices for unread messages, connection requests, and event RSVPs.

Read state stays where it already lives: a message is unread until the
conversation is opened, a connection request stays until it is answered, and
an event RSVP is new until the host opens the event or the notifications page.
One RSVP row is one notice.
"""
from clubs.chat import club_chat_notices, club_chat_unread_count
from connections.services import incoming_requests, pending_request_count
from events.models import EventAdminInvite, RSVP
from messaging.services import conversations_for, mark_conversation_read, unread_count


def rsvp_notices(user):
    """New RSVPs to this student's events, excluding an RSVP they made themselves."""
    return (
        RSVP.objects.filter(event__creator=user, seen_by_host=False)
        .exclude(student=user)
        .select_related("event", "student")
        .order_by("-created_at", "-pk")
    )


def mark_rsvps_seen(user, event=None):
    """Clear RSVP notices for this host, for one event or for all their events."""
    notices = RSVP.objects.filter(event__creator=user, seen_by_host=False)
    if event is not None:
        notices = notices.filter(event=event)
    return notices.update(seen_by_host=True)


def admin_invite_notices(user):
    """Pending event-admin invites for this student. Accepted ones are not notices."""
    return (
        EventAdminInvite.objects.filter(student=user, status=EventAdminInvite.Status.PENDING)
        .select_related("event", "event__creator")
        .order_by("-created_at", "-pk")
    )


def counts_for(user):
    message_unread_count = unread_count(user)
    connection_request_count = pending_request_count(user)
    rsvp_notice_count = rsvp_notices(user).count()
    admin_invite_count = admin_invite_notices(user).count()
    club_chat_count = club_chat_unread_count(user)
    return {
        "message_unread_count": message_unread_count,
        "connection_request_count": connection_request_count,
        "rsvp_notice_count": rsvp_notice_count,
        "admin_invite_count": admin_invite_count,
        "club_chat_count": club_chat_count,
        "notification_count": (
            message_unread_count
            + connection_request_count
            + rsvp_notice_count
            + admin_invite_count
            + club_chat_count
        ),
    }


def unread_conversations(user):
    """Conversations that still have messages this student has not opened."""
    items = []
    for conversation in conversations_for(user):
        if not conversation.unread:
            continue
        conversation.notice = (
            conversation.messages.filter(recipient=user, is_read=False)
            .select_related("sender", "listing")
            .order_by("-timestamp", "-pk")
            .first()
        )
        items.append(conversation)
    return items


def mark_messages_read(user):
    """Mark every unread message addressed to this student as read."""
    cleared = 0
    for conversation in conversations_for(user):
        if conversation.unread:
            cleared += mark_conversation_read(conversation, user)
    return cleared


def connection_request_notices(user):
    return incoming_requests(user)
