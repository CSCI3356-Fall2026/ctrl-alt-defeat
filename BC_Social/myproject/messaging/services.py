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


def visible_messages(conversation, user):
    """Messages in this conversation that `user` hasn't deleted on their side."""
    messages = conversation.messages.exclude(hidden_for=user)
    cleared_at = conversation.cleared_at_for(user)
    if cleared_at is not None:
        messages = messages.filter(timestamp__gt=cleared_at)
    return messages


def conversation_messages(conversation, user=None):
    if conversation is None:
        return Message.objects.none()
    messages = visible_messages(conversation, user) if user is not None else conversation.messages.all()
    return messages.select_related(
        'sender', 'listing', 'coffee_chat_request__mentor__user', 'coffee_chat_request__student',
    ).order_by('timestamp', 'pk')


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
    visible = []
    for conversation in conversations:
        conversation.other = conversation.other_participant(user)
        conversation.last_message = visible_messages(conversation, user).order_by('-timestamp', '-pk').first()
        if conversation.last_message is not None:  # skip conversations this student deleted
            visible.append(conversation)
    return visible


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


class NotAParticipant(Exception):
    """Only the two students in a conversation can change it."""


def hide_message(message, user):
    """Delete a message for `user` only. The other student still sees it."""
    if user.pk not in (message.sender_id, message.recipient_id):
        raise NotAParticipant('You can only delete messages in your own conversations.')
    message.hidden_for.add(user)
    if message.recipient_id == user.pk and not message.is_read:
        Message.objects.filter(pk=message.pk).update(is_read=True)


def clear_conversation(conversation, user):
    """Delete a whole conversation for `user` only.

    Everything sent so far disappears from their inbox; the other student's copy
    is untouched. If a new message arrives later, the conversation reappears
    with just the new messages.
    """
    if not conversation.includes(user):
        raise NotAParticipant('You can only delete your own conversations.')
    now = timezone.now()
    field = 'a_cleared_at' if user.pk == conversation.user_a_id else 'b_cleared_at'
    Conversation.objects.filter(pk=conversation.pk).update(**{field: now})
    conversation.messages.filter(recipient=user, is_read=False).update(is_read=True)


def post_coffee_chat_request(chat_request):
    """Show a new coffee chat request in both students' Coffee Chats tab.

    The student's note becomes a request card. It is not a normal message:
    neither side can reply until the mentor accepts (see send_message).
    """
    student, mentor_user = chat_request.student, chat_request.mentor.user
    conversation = Conversation.between(student, mentor_user, category=Conversation.Category.COFFEE_CHATS)
    message = Message.objects.create(
        conversation=conversation,
        sender=student,
        recipient=mentor_user,
        content=chat_request.note,
        coffee_chat_request=chat_request,
    )
    Conversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    return message


def latest_coffee_chat_request(a, b):
    """The most recent coffee chat request between two students, either direction."""
    from coffeechats.models import CoffeeChatRequest
    return (
        CoffeeChatRequest.objects.filter(Q(student=a, mentor__user=b) | Q(student=b, mentor__user=a))
        .select_related('mentor__user', 'student')
        .order_by('-created_at', '-pk')
        .first()
    )
