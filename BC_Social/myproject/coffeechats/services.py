"""Coffee chat requests appear in Messaging as pending cards; replies open only after the mentor accepts."""
from django.db import transaction
from django.utils import timezone

from connections.services import connect_users
from messaging.services import post_coffee_chat_request

from .models import CoffeeChatRequest, MentorProfile


class CoffeeChatRuleError(ValueError):
    pass


@transaction.atomic
def request_chat(student, mentor, note):
    # Serialize requests for a mentor, including the initial request for a pair.
    mentor = MentorProfile.objects.select_for_update().get(pk=mentor.pk)
    if student.pk == mentor.user_id:
        raise CoffeeChatRuleError("You cannot request a coffee chat with yourself.")
    if not (mentor.user.is_active and mentor.is_opted_in and mentor.accepting_requests and mentor.is_upperclassman):
        raise CoffeeChatRuleError("This mentor is not accepting coffee chat requests.")
    note = (note or "").strip()
    if not note or len(note) > 500:
        raise CoffeeChatRuleError("Please enter a note between 1 and 500 characters.")
    existing = CoffeeChatRequest.objects.filter(student=student, mentor=mentor).filter(
        status__in=[CoffeeChatRequest.Status.PENDING, CoffeeChatRequest.Status.ACCEPTED],
    ).first()
    if existing:
        raise CoffeeChatRuleError("You already have a pending or accepted request with this mentor.")
    chat_request = CoffeeChatRequest.objects.create(student=student, mentor=mentor, note=note)
    # Show it straight away in both students' Coffee Chats messages, marked pending.
    post_coffee_chat_request(chat_request)
    return chat_request


@transaction.atomic
def respond_to_request(chat_request, mentor_user, *, accept):
    chat_request = CoffeeChatRequest.objects.select_for_update().select_related(
        "mentor__user", "student",
    ).get(pk=chat_request.pk)
    if chat_request.mentor.user_id != mentor_user.pk:
        raise CoffeeChatRuleError("Only the requested mentor can answer this request.")
    if chat_request.status != CoffeeChatRequest.Status.PENDING:
        raise CoffeeChatRuleError("This request has already been answered.")
    if accept:
        if not chat_request.student.is_active or not mentor_user.is_active:
            raise CoffeeChatRuleError("Both students must have active accounts.")
        connect_users(chat_request.student, mentor_user)
    chat_request.status = (
        CoffeeChatRequest.Status.ACCEPTED if accept else CoffeeChatRequest.Status.DECLINED
    )
    chat_request.responded_at = timezone.now()
    chat_request.save(update_fields=["status", "responded_at"])
    # The request card in Messaging already holds the note; it now shows as
    # accepted (replies open) or declined.
    return chat_request
