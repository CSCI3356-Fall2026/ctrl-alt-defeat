from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.template.loader import render_to_string
from django.views.decorators.http import require_http_methods

from connections import services as connection_services
from marketplace.models import Listing

from . import services
from .forms import MessageForm, MarketplaceMessageForm, ReplyForm
from .models import Conversation, Message


def _category(request, listing=None):
    value = request.POST.get("category") or request.GET.get("category")
    value = value or (Conversation.Category.MARKETPLACE if listing else Conversation.Category.CONNECTIONS)
    if value not in Conversation.Category.values:
        raise Http404("Unknown messaging category")
    return value


def _tabs(user, category):
    return [
        {"value": value, "label": label, "active": value == category,
         "unread": Message.objects.filter(recipient=user, is_read=False, conversation__category=value).count()}
        for value, label in Conversation.Category.choices
    ]


def _chat_url(user_id, category):
    url = reverse("messaging_conversation", args=[user_id])
    return url if category == Conversation.Category.CONNECTIONS else f"{url}?category={category}"


def _conversation_list(user, category, query):
    chats = services.conversations_for(user, category=category)
    if query:
        query = query.casefold()
        chats = [chat for chat in chats if query in (
            chat.other.get_full_name() + " " + chat.other.username + " " + chat.other.email
        ).casefold()]
    return chats


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def inbox(request):
    category = _category(request)
    form_class = MarketplaceMessageForm if category == "marketplace" else MessageForm
    form = form_class(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            services.send_message(
                request.user, form.cleaned_data["recipient"], form.cleaned_data["content"],
                category=category, listing=form.cleaned_data.get("listing"),
            )
        except (services.MessagingNotAllowed, services.InvalidMessage) as error:
            form.add_error(None, str(error))
        else:
            return redirect(_chat_url(form.cleaned_data["recipient"].pk, category)) if category != "connections" else redirect("messaging_inbox")

    received = Message.objects.filter(recipient=request.user, conversation__category=category).select_related("sender").order_by("-timestamp", "-pk")
    sent = Message.objects.filter(sender=request.user, conversation__category=category).select_related("recipient").order_by("-timestamp", "-pk")
    return render(request, "messaging/inbox.html", {
        "form": form,
        "category": category,
        "category_label": Conversation.Category(category).label,
        "tabs": _tabs(request.user, category),
        "conversations": _conversation_list(request.user, category, request.GET.get("q", "").strip()),
        "query": request.GET.get("q", "").strip(),
        "received_messages": Paginator(received, 20).get_page(request.GET.get("received_page")),
        "sent_messages": Paginator(sent, 20).get_page(request.GET.get("sent_page")),
    })


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def conversation(request, user_id):
    other = get_object_or_404(get_user_model(), pk=user_id, is_active=True)
    if other.pk == request.user.pk:
        return redirect("messaging_inbox")

    listing = None
    listing_id = request.POST.get("listing") or request.GET.get("listing", "")
    if listing_id and str(listing_id).isdigit():
        listing = get_object_or_404(Listing, pk=int(listing_id), seller_id__in=[request.user.pk, other.pk])
    category = _category(request, listing)
    connected = connection_services.are_connected(request.user, other)
    allowed = connected and (category != "coffee_chats" or services.has_coffee_chat(request.user, other))
    status = 200
    form = ReplyForm(initial={"listing": listing, "category": category})
    if request.method == "POST":
        form = ReplyForm(request.POST)
        if form.is_valid():
            try:
                services.send_message(
                    request.user, other, form.cleaned_data["content"],
                    listing=form.cleaned_data["listing"], category=category,
                )
            except services.MessagingNotAllowed as error:
                form.add_error(None, str(error))
                status = 403
            except services.InvalidMessage as error:
                form.add_error("content", str(error))
            else:
                return redirect(_chat_url(other.pk, category))

    chat = services.get_conversation(request.user, other, category=category)
    services.mark_conversation_read(chat, request.user)
    context = {
        "other": other,
        "chat_messages": list(services.conversation_messages(chat)),
        "connected": connected,
        "can_reply": allowed,
        "listing": listing,
        "form": form,
        "category": category,
        "category_label": Conversation.Category(category).label,
        "tabs": _tabs(request.user, category),
        "conversations": _conversation_list(request.user, category, request.GET.get("q", "").strip()),
        "query": request.GET.get("q", "").strip(),
    }
    if request.method == "GET" and request.GET.get("live") == "1":
        messages = context["chat_messages"]
        response = JsonResponse({
            "history": render_to_string("messaging/includes/history.html", context, request=request),
            "conversations": render_to_string("messaging/includes/conversation_items.html", context, request=request),
            "tabs": render_to_string("messaging/includes/tabs.html", context, request=request),
            "last_message_id": messages[-1].pk if messages else 0,
            "message_count": len(messages),
        })
        response["Cache-Control"] = "no-store"
        return response
    return render(request, "messaging/conversation.html", context, status=status)
