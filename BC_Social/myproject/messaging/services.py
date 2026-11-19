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


def send_message(sender, recipient, content, listing=None, category=None):
    content = (content or '').strip()
    if not content:
        raise InvalidMessage('Message cannot be empty.')
    if len(content) > MAX_MESSAGE_LENGTH:
        raise InvalidMessage(f'Messages can be up to {MAX_MESSAGE_LENGTH:,} characters.')
    if not can_message(sender, recipient):
        raise MessagingNotAllowed('You can only message students you are connected with.')

    category = category or (Conversation.Category.MARKETPLACE if listing else Conversation.Category.CONNECTIONS)
    if category not in Conversation.Category.values:
        raise InvalidMessage('Choose a valid messaging category.')
    if listing and (category != Conversation.Category.MARKETPLACE or listing.seller_id not in (sender.pk, recipient.pk)):
        raise InvalidMessage('The listing must belong to a participant in a marketplace conversation.')
    if category == Conversation.Category.COFFEE_CHATS and not has_coffee_chat(sender, recipient):
        raise MessagingNotAllowed('A mentor must accept the coffee chat request before messaging.')
    conversation = Conversation.between(sender, recipient, category=category)
    message = Message.objects.create(
        conversation=conversation,
        sender=sender,
        recipient=recipient,
        content=content,
        listing=listing,
    )
    Conversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    return message


def get_conversation(a, b, category=Conversation.Category.CONNECTIONS):
    """The existing conversation between two students, or None (doesn't create one)."""
    low, high = sorted((a, b), key=lambda user: user.pk)
    return Conversation.objects.filter(user_a=low, user_b=high, category=category).first()


def conversation_messages(conversation):
    if conversation is None:
        return Message.objects.none()
    return conversation.messages.select_related('sender', 'listing').order_by('timestamp', 'pk')


def conversations_for(user, category=None):
    """The student's conversations, newest activity first.

    Each one has .other (the other student), .last_message and .unread
    (messages to `user` not read yet).
    """
    queryset = Conversation.objects.filter(Q(user_a=user) | Q(user_b=user))
    if category is not None:
        queryset = queryset.filter(category=category)
    conversations = list(
        queryset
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


def has_coffee_chat(a, b):
    from coffeechats.models import CoffeeChatRequest
    return CoffeeChatRequest.objects.filter(
        Q(student=a, mentor__user=b) | Q(student=b, mentor__user=a),
        status=CoffeeChatRequest.Status.ACCEPTED,
    ).exists()
