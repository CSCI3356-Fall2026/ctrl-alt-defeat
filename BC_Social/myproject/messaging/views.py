from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from connections import services as connection_services
from marketplace.models import Listing

from . import services
from .forms import MessageForm, ReplyForm
from .models import Message


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def inbox(request):
    form = MessageForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            services.send_message(
                request.user,
                form.cleaned_data["recipient"],
                form.cleaned_data["content"],
            )
        except (services.MessagingNotAllowed, services.InvalidMessage) as error:
            form.add_error(None, str(error))
        else:
            # Redirect so refreshing the page doesn't send the message again.
            return redirect("messaging_inbox")

    received_messages = Message.objects.filter(recipient=request.user).select_related(
        "sender"
    ).order_by("-timestamp", "-pk")
    sent_messages = Message.objects.filter(sender=request.user).select_related(
        "recipient"
    ).order_by("-timestamp", "-pk")

    return render(request, "messaging/inbox.html", {
        "form": form,
        "conversations": services.conversations_for(request.user),
        "received_messages": Paginator(received_messages, 20).get_page(request.GET.get("received_page")),
        "sent_messages": Paginator(sent_messages, 20).get_page(request.GET.get("sent_page")),
    })


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def conversation(request, user_id):
    """The chat with one student: full history in order, plus a reply box.

    Other features link here, e.g. /messaging/with/<seller id>/?listing=<listing id>.
    """
    other = get_object_or_404(get_user_model(), pk=user_id, is_active=True)
    if other.pk == request.user.pk:
        return redirect("messaging_inbox")

    connected = connection_services.are_connected(request.user, other)
    listing = None
    listing_id = request.GET.get("listing", "")
    if listing_id.isdigit():
        listing = Listing.objects.filter(pk=int(listing_id)).first()

    status = 200
    form = ReplyForm(initial={"listing": listing})
    if request.method == "POST":
        form = ReplyForm(request.POST)
        if form.is_valid():
            try:
                services.send_message(
                    request.user, other,
                    form.cleaned_data["content"],
                    listing=form.cleaned_data["listing"],
                )
            except services.MessagingNotAllowed as error:
                form.add_error(None, str(error))
                status = 403
            except services.InvalidMessage as error:
                form.add_error("content", str(error))
            else:
                return redirect("messaging_conversation", user_id=other.pk)

    chat = services.get_conversation(request.user, other)
    services.mark_conversation_read(chat, request.user)

    return render(request, "messaging/conversation.html", {
        "other": other,
        "chat_messages": services.conversation_messages(chat),
        "connected": connected,
        "listing": listing,
        "form": form,
    }, status=status)
