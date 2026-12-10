
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.db.models import Count, Max, OuterRef, Subquery
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.urls import reverse
from django.template.loader import render_to_string
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
)

from clubs.chat import club_chat_notices, club_chat_unread_count
from clubs.models import Club, ClubMembership, ClubMessage
from connections import services as connection_services
from marketplace.models import Listing

from . import services
from .forms import (
    MessageForm,
    MarketplaceMessageForm,
    ReplyForm,
)
from .models import Conversation, Message


def _category(request, listing=None):
    value = (
        request.POST.get("category")
        or request.GET.get("category")
    )

    value = value or (
        Conversation.Category.MARKETPLACE
        if listing
        else Conversation.Category.CONNECTIONS
    )

    if value not in Conversation.Category.values:
        raise Http404("Unknown messaging category")

    return value


def _tabs(user, category):
    return [
        {
            "value": value,
            "label": label,
            "active": value == category,
            "unread": Message.objects.filter(
                recipient=user,
                is_read=False,
                conversation__category=value,
            ).count(),
        }
        for value, label in Conversation.Category.choices
    ] + [{
        "value": "clubs", "label": "Club Chats", "active": category == "clubs",
        "unread": club_chat_unread_count(user),
    }]


def _chat_url(user_id, category):
    url = reverse(
        "messaging_conversation",
        args=[user_id],
    )

    if category == Conversation.Category.CONNECTIONS:
        return url

    return f"{url}?category={category}"


def _conversation_list(user, category, query):
    chats = services.conversations_for(
        user,
        category=category,
    )

    if query:
        query = query.casefold()

        chats = [
            chat for chat in chats
            if query in (
                chat.other.get_full_name()
                + " "
                + chat.other.username
                + " "
                + chat.other.email
            ).casefold()
        ]

    return chats


@login_required(login_url="home")
@require_http_methods(["GET"])
def club_inbox(request):
    latest = ClubMessage.objects.filter(club_id=OuterRef("pk")).order_by("-created_at", "-pk")
    clubs = Club.objects.filter(
        pk__in=ClubMembership.objects.filter(user=request.user).values("club_id")
    ).annotate(
        member_count=Count("memberships", distinct=True),
        last_activity=Max("messages__created_at"),
        preview=Subquery(latest.values("content")[:1]),
    ).order_by("-last_activity", "name")
    unread = {notice.club_id: notice.unread for notice in club_chat_notices(request.user)}
    for club in clubs:
        club.unread = unread.get(club.pk, 0)
    return render(request, "messaging/clubs.html", {
        "clubs": clubs, "tabs": _tabs(request.user, "clubs"),
    })


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def inbox(request):
    category = _category(request)

    form_class = (
        MarketplaceMessageForm
        if category == Conversation.Category.MARKETPLACE
        else MessageForm
    )

    form = form_class(
        request.POST if request.method == "POST" else None,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        try:
            services.send_message(
                request.user,
                form.cleaned_data["recipient"],
                form.cleaned_data["content"],
                category=category,
                listing=form.cleaned_data.get("listing"),
            )
        except (
            services.MessagingNotAllowed,
            services.InvalidMessage,
        ) as error:
            form.add_error(None, str(error))

        else:
            recipient = form.cleaned_data["recipient"]

            if category != Conversation.Category.CONNECTIONS:
                return redirect(
                    _chat_url(recipient.pk, category)
                )

            return redirect("messaging_inbox")

    people = (
        connection_services.connections_of(request.user)
        .order_by(
            "first_name",
            "last_name",
            "username",
        )
    )

    return render(
        request,
        "messaging/inbox.html",
        {
            "form": form,
            "category": category,
            "category_label": Conversation.Category(
                category
            ).label,
            "tabs": _tabs(request.user, category),
            "conversations": _conversation_list(
                request.user,
                category,
                request.GET.get("q", "").strip(),
            ),
            "query": request.GET.get("q", "").strip(),
            "people": people,
            "connection_requests":
                connection_services.pending_request_count(
                    request.user
                ),
        },
    )


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def conversation(request, user_id):
    other = get_object_or_404(
        get_user_model(),
        pk=user_id,
        is_active=True,
    )

    if other.pk == request.user.pk:
        return redirect("messaging_inbox")

    listing = None

    listing_id = (
        request.POST.get("listing")
        or request.GET.get("listing", "")
    )

    if listing_id and str(listing_id).isdigit():
        listing = get_object_or_404(
            Listing,
            pk=int(listing_id),
            seller_id__in=[
                request.user.pk,
                other.pk,
            ],
        )

    category = _category(request, listing)

    # A listing is only valid in Marketplace chat.
    if (
        listing
        and category != Conversation.Category.MARKETPLACE
    ):
        raise Http404(
            "Listing context requires Marketplace messaging."
        )

    connected = connection_services.are_connected(
        request.user,
        other,
    )

    chat = services.get_conversation(
        request.user,
        other,
        category=category,
    )

    # The central service decides whether a message
    # is permitted, including the Marketplace exception.
    allowed = services.can_message(
        request.user,
        other,
        category=category,
        listing=listing,
    )

    form = ReplyForm(
        initial={
            "listing": listing,
            "category": category,
        }
    )

    status = 200

    if request.method == "POST":
        form = ReplyForm(request.POST)

        if form.is_valid():
            try:
                services.send_message(
                    request.user,
                    other,
                    form.cleaned_data["content"],
                    listing=form.cleaned_data["listing"],
                    category=category,
                )

            except services.MessagingNotAllowed as error:
                form.add_error(None, str(error))
                status = 403

            except services.InvalidMessage as error:
                form.add_error("content", str(error))

            else:
                return redirect(
                    _chat_url(other.pk, category)
                )

    # Refresh after a successful or unsuccessful POST.
    chat = services.get_conversation(
        request.user,
        other,
        category=category,
    )

    services.mark_conversation_read(
        chat,
        request.user,
    )

    coffee_request = None

    if category == Conversation.Category.COFFEE_CHATS:
        coffee_request = (
            services.latest_coffee_chat_request(
                request.user,
                other,
            )
        )

    context = {
        "other": other,
        "chat_messages": list(
            services.conversation_messages(
                chat,
                request.user,
            )
        ),
        "chat": chat,
        "coffee_request": coffee_request,
        "is_mentor": (
            coffee_request is not None
            and coffee_request.mentor.user_id
                == request.user.pk
        ),
        "connected": connected,
        "can_reply": allowed,
        "listing": listing,
        "form": form,
        "category": category,
        "category_label": Conversation.Category(
            category
        ).label,
        "tabs": _tabs(request.user, category),
        "conversations": _conversation_list(
            request.user,
            category,
            request.GET.get("q", "").strip(),
        ),
        "query": request.GET.get("q", "").strip(),
    }

    if (
        request.method == "GET"
        and request.GET.get("live") == "1"
    ):
        messages = context["chat_messages"]

        response = JsonResponse(
            {
                "history": render_to_string(
                    "messaging/includes/history.html",
                    context,
                    request=request,
                ),
                "conversations": render_to_string(
                    "messaging/includes/conversation_items.html",
                    context,
                    request=request,
                ),
                "tabs": render_to_string(
                    "messaging/includes/tabs.html",
                    context,
                    request=request,
                ),
                "last_message_id": (
                    messages[-1].pk
                    if messages
                    else 0
                ),
                "message_count": len(messages),
            }
        )

        response["Cache-Control"] = "no-store"
        return response

    return render(
        request,
        "messaging/conversation.html",
        context,
        status=status,
    )


@login_required(login_url="home")
@require_POST
def delete_message(request, message_id):
    message = get_object_or_404(
        Message.objects.select_related("conversation"),
        pk=message_id,
    )

    try:
        services.hide_message(
            message,
            request.user,
        )

    except services.NotAParticipant:
        raise Http404

    other = (
        message.conversation.other_participant(
            request.user
        )
    )

    return redirect(
        _chat_url(
            other.pk,
            message.conversation.category,
        )
    )


@login_required(login_url="home")
@require_POST
def delete_conversation(request, user_id):
    other = get_object_or_404(
        get_user_model(),
        pk=user_id,
    )

    category = _category(request)

    chat = services.get_conversation(
        request.user,
        other,
        category=category,
    )

    if chat is not None:
        services.clear_conversation(
            chat,
            request.user,
        )

    return redirect(
        f"{reverse('messaging_inbox')}?category={category}"
    )
