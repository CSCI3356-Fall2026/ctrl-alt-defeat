"""In-app notices for unread messages and incoming connection requests.

Read state stays where it already lives: a message is unread until the
conversation is opened, and a connection request stays until it is answered.
This module only gathers those two lists for the notifications page and sidebar.
"""
from connections.services import incoming_requests, pending_request_count
from messaging.services import conversations_for, mark_conversation_read, unread_count


def counts_for(user):
    message_unread_count = unread_count(user)
    connection_request_count = pending_request_count(user)
    return {
        "message_unread_count": message_unread_count,
        "connection_request_count": connection_request_count,
        "notification_count": message_unread_count + connection_request_count,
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
