"""Shared messaging backend (Delivery 4, Role 1).

Other features send messages through these functions so the connection rule
(Critical Requirement 7: only connected students can message) is always applied.

    from messaging.services import send_message
    send_message(request.user, seller, "Is this still available?", listing=listing)
"""
from django.db.models import Count, Q
from django.utils import timezone

from connections.services import are_connected

from .models import Conversation, Message

MAX_MESSAGE_LENGTH = 5000


class MessagingNotAllowed(Exception):
    """The two students aren't connected, so they can't message."""


class InvalidMessage(ValueError):
    """Empty or too-long message."""


def can_message(sender, recipient):
    return recipient.is_active and are_connected(sender, recipient)


def send_message(sender, recipient, content, listing=None):
    content = (content or '').strip()
    if not content:
        raise InvalidMessage('Message cannot be empty.')
    if len(content) > MAX_MESSAGE_LENGTH:
        raise InvalidMessage(f'Messages can be up to {MAX_MESSAGE_LENGTH:,} characters.')
    if not can_message(sender, recipient):
        raise MessagingNotAllowed('You can only message students you are connected with.')

    conversation = Conversation.between(sender, recipient)
    message = Message.objects.create(
        conversation=conversation,
        sender=sender,
        recipient=recipient,
        content=content,
        listing=listing,
    )
    Conversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    return message


def get_conversation(a, b):
    """The existing conversation between two students, or None (doesn't create one)."""
    low, high = sorted((a, b), key=lambda user: user.pk)
    return Conversation.objects.filter(user_a=low, user_b=high).first()


def conversation_messages(conversation):
    if conversation is None:
        return Message.objects.none()
    return conversation.messages.select_related('sender', 'listing').order_by('timestamp', 'pk')


def conversations_for(user):
    """The student's conversations, newest activity first.

    Each one has .other (the other student), .last_message and .unread
    (messages to `user` not read yet).
    """
    conversations = list(
        Conversation.objects.filter(Q(user_a=user) | Q(user_b=user))
        .filter(messages__isnull=False)
        .distinct()
        .select_related('user_a', 'user_b')
        .annotate(unread=Count(
            'messages', filter=Q(messages__recipient=user, messages__is_read=False), distinct=True,
        ))
        .order_by('-updated_at', '-pk')
    )
    for conversation in conversations:
        conversation.other = conversation.other_participant(user)
        conversation.last_message = conversation.messages.order_by('-timestamp', '-pk').first()
    return conversations


def mark_conversation_read(conversation, user):
    """Mark everything sent to `user` in this conversation as read."""
    if conversation is None:
        return 0
    return conversation.messages.filter(recipient=user, is_read=False).update(is_read=True)


def unread_count(user):
    """Total unread messages, for the notification badge (Role 6)."""
    return Message.objects.filter(recipient=user, is_read=False).count()
