from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .forms import MessageForm
from .models import Message


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def inbox(request):
    form = MessageForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        Message.objects.create(
            sender=request.user,
            recipient=form.cleaned_data["recipient"],
            content=form.cleaned_data["content"],
        )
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
        "received_messages": Paginator(received_messages, 20).get_page(request.GET.get("received_page")),
        "sent_messages": Paginator(sent_messages, 20).get_page(request.GET.get("sent_page")),
    })
