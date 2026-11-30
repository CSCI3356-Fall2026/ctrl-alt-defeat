
"""Shared messaging services for Eagle Bridge."""

from django.db.models import Count, Q
from django.utils import timezone

from connections.services import are_connected

from .models import Conversation, Message

MAX_MESSAGE_LENGTH = 5000


class MessagingNotAllowed(Exception):
    """The student cannot send this type of message."""


class InvalidMessage(ValueError):
    """The message or listing context is invalid."""


def has_coffee_chat(a, b):
    from coffeechats.models import CoffeeChatRequest

    return CoffeeChatRequest.objects.filter(
        Q(student=a, mentor__user=b)
        | Q(student=b, mentor__user=a),
        status=CoffeeChatRequest.Status.ACCEPTED,
    ).exists()


def get_conversation(
    a, b, category=Conversation.Category.CONNECTIONS
):
    if a.pk == b.pk:
        return None

    low, high = sorted(
        (a, b), key=lambda user: user.pk
    )

    return Conversation.objects.filter(
        user_a=low,
        user_b=high,
        category=category,
    ).first()


def can_message(
    sender,
    recipient,
    category=Conversation.Category.CONNECTIONS,
    listing=None,
):
    if (
        not sender.is_authenticated
        or not sender.is_active
        or not recipient.is_active
        or sender.pk == recipient.pk
    ):
        return False

    if category == Conversation.Category.CONNECTIONS:
        return are_connected(sender, recipient)

    if category == Conversation.Category.COFFEE_CHATS:
        return (
            are_connected(sender, recipient)
            and has_coffee_chat(sender, recipient)
        )

    if category == Conversation.Category.MARKETPLACE:
        # Existing Marketplace conversations can continue,
        # even after a listing is marked sold or deleted.
        existing = get_conversation(
            sender, recipient, category
        )

        if existing and existing.messages.exists():
            return True

        # A NEW conversation must be initiated by a buyer
        # about an available listing owned by the recipient.
        return bool(
            listing is not None
            and listing.pk is not None
            and listing.seller_id == recipient.pk
            and not listing.is_sold
        )

    return False


def send_message(
    sender,
    recipient,
    content,
    listing=None,
    category=None,
):
    content = (content or "").strip()

    if not content:
        raise InvalidMessage("Message cannot be empty.")

    if len(content) > MAX_MESSAGE_LENGTH:
        raise InvalidMessage(
            f"Messages can be up to "
            f"{MAX_MESSAGE_LENGTH:,} characters."
        )

    category = category or (
        Conversation.Category.MARKETPLACE
        if listing
        else Conversation.Category.CONNECTIONS
    )

    if category not in Conversation.Category.values:
        raise InvalidMessage(
            "Choose a valid messaging category."
        )

    if listing is not None:
        if category != Conversation.Category.MARKETPLACE:
            raise InvalidMessage(
                "Listings are only supported in "
                "Marketplace conversations."
            )

        if listing.seller_id not in (
            sender.pk, recipient.pk
        ):
            raise InvalidMessage(
                "The listing must belong to one of "
                "the conversation participants."
            )

    if not can_message(
        sender,
        recipient,
        category=category,
        listing=listing,
    ):
        if category == Conversation.Category.MARKETPLACE:
            raise MessagingNotAllowed(
                "Start a Marketplace conversation "
                "from an available listing, or "
                "continue an existing conversation."
            )

        if category == Conversation.Category.COFFEE_CHATS:
            raise MessagingNotAllowed(
                "A mentor must accept the coffee chat "
                "request, and you must be connected, "
                "before messaging."
            )

        raise MessagingNotAllowed(
            "You can only send personal messages "
            "to accepted connections."
        )

    conversation = Conversation.between(
        sender,
        recipient,
        category=category,
    )

    message = Message.objects.create(
        conversation=conversation,
        sender=sender,
        recipient=recipient,
        content=content,
        listing=listing,
    )

    Conversation.objects.filter(
        pk=conversation.pk
    ).update(updated_at=timezone.now())

    return message


def visible_messages(conversation, user):
    messages = conversation.messages.exclude(
        hidden_for=user
    )

    cleared_at = conversation.cleared_at_for(user)

    if cleared_at is not None:
        messages = messages.filter(
            timestamp__gt=cleared_at
        )

    return messages


def conversation_messages(conversation, user=None):
    if conversation is None:
        return Message.objects.none()

    messages = (
        visible_messages(conversation, user)
        if user is not None
        else conversation.messages.all()
    )

    return messages.select_related(
        "sender",
        "listing",
        "coffee_chat_request__mentor__user",
        "coffee_chat_request__student",
    ).order_by("timestamp", "pk")


def conversations_for(user, category=None):
    queryset = Conversation.objects.filter(
        Q(user_a=user) | Q(user_b=user)
    )

    if category is not None:
        queryset = queryset.filter(category=category)

    conversations = list(
        queryset
        .filter(messages__isnull=False)
        .distinct()
        .select_related("user_a", "user_b")
        .annotate(
            unread=Count(
                "messages",
                filter=Q(
                    messages__recipient=user,
                    messages__is_read=False,
                ),
                distinct=True,
            )
        )
        .order_by("-updated_at", "-pk")
    )

    visible = []

    for conversation in conversations:
        conversation.other = (
            conversation.other_participant(user)
        )

        conversation.last_message = (
            visible_messages(conversation, user)
            .order_by("-timestamp", "-pk")
            .first()
        )

        if conversation.last_message is not None:
            visible.append(conversation)

    return visible


def mark_conversation_read(conversation, user):
    if conversation is None:
        return 0

    return conversation.messages.filter(
        recipient=user,
        is_read=False,
    ).update(is_read=True)


def unread_count(user):
    return Message.objects.filter(
        recipient=user,
        is_read=False,
    ).count()


class NotAParticipant(Exception):
    """Only conversation participants may modify it."""


def hide_message(message, user):
    if user.pk not in (
        message.sender_id,
        message.recipient_id,
    ):
        raise NotAParticipant(
            "You can only delete messages in "
            "your own conversations."
        )

    message.hidden_for.add(user)

    if (
        message.recipient_id == user.pk
        and not message.is_read
    ):
        Message.objects.filter(
            pk=message.pk
        ).update(is_read=True)


def clear_conversation(conversation, user):
    if not conversation.includes(user):
        raise NotAParticipant(
            "You can only delete your own conversations."
        )

    now = timezone.now()

    field = (
        "a_cleared_at"
        if user.pk == conversation.user_a_id
        else "b_cleared_at"
    )

    Conversation.objects.filter(
        pk=conversation.pk
    ).update(**{field: now})

    conversation.messages.filter(
        recipient=user,
        is_read=False,
    ).update(is_read=True)


def post_coffee_chat_request(chat_request):
    student = chat_request.student
    mentor_user = chat_request.mentor.user

    conversation = Conversation.between(
        student,
        mentor_user,
        category=Conversation.Category.COFFEE_CHATS,
    )

    message = Message.objects.create(
        conversation=conversation,
        sender=student,
        recipient=mentor_user,
        content=chat_request.note,
        coffee_chat_request=chat_request,
    )

    Conversation.objects.filter(
        pk=conversation.pk
    ).update(updated_at=timezone.now())

    return message


def latest_coffee_chat_request(a, b):
    from coffeechats.models import CoffeeChatRequest

    return (
        CoffeeChatRequest.objects.filter(
            Q(student=a, mentor__user=b)
            | Q(student=b, mentor__user=a)
        )
        .select_related("mentor__user", "student")
        .order_by("-created_at", "-pk")
        .first()
    )
