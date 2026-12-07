"""Group chat for one club.

Direct messages stay in the messaging app. A club chat is one thread shared by
the current members. Leaving the club, or being removed, closes the thread.
"""
from django.utils import timezone

from .models import ClubChatRead, ClubMembership, ClubMessage

MAX_MESSAGE_LENGTH = 5000


class ClubChatError(Exception):
    """Raised when a club chat action breaks a membership or message rule."""


def is_member(user, club):
    return ClubMembership.objects.filter(user=user, club=club).exists()


def messages_for(club):
    return club.messages.select_related("sender")


def post_message(user, club, content):
    if not is_member(user, club):
        raise ClubChatError("Only members can send messages in this club.")
    content = (content or "").strip()
    if not content:
        raise ClubChatError("Message cannot be empty.")
    if len(content) > MAX_MESSAGE_LENGTH:
        raise ClubChatError(f"Messages can be up to {MAX_MESSAGE_LENGTH:,} characters.")
    return ClubMessage.objects.create(club=club, sender=user, content=content)


def mark_read(user, club):
    ClubChatRead.objects.update_or_create(
        club=club,
        user=user,
        defaults={"last_read_at": timezone.now()},
    )


def _unread_queryset(membership):
    """Messages from other people after this member joined and last opened the chat."""
    messages = (
        ClubMessage.objects.filter(club=membership.club, created_at__gte=membership.joined_at)
        .exclude(sender=membership.user)
    )
    last_read = (
        ClubChatRead.objects.filter(club=membership.club, user=membership.user)
        .values_list("last_read_at", flat=True)
        .first()
    )
    if last_read is not None:
        messages = messages.filter(created_at__gt=last_read)
    return messages


def club_chat_notices(user):
    """One notice per club that still has messages this member has not opened."""
    notices = []
    memberships = ClubMembership.objects.filter(user=user).select_related("club")
    for membership in memberships:
        unread = _unread_queryset(membership)
        latest = unread.select_related("sender", "club").order_by("-created_at", "-pk").first()
        if latest is None:
            continue
        latest.unread = unread.count()
        notices.append(latest)
    notices.sort(key=lambda message: (message.created_at, message.pk), reverse=True)
    return notices


def club_chat_unread_count(user):
    return sum(notice.unread for notice in club_chat_notices(user))
