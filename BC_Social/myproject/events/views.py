
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.utils import timezone
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
)

from .forms import EventForm
from .models import Event, RSVP
from .services import (
    RSVPNotOpen,
    attending_connections,
    cancel_rsvp,
    rsvp_to_event,
)


EVENT_TIME_ZONE = ZoneInfo("America/New_York")


@login_required(login_url="home")
def event_list(request):
    with timezone.override(EVENT_TIME_ZONE):
        return render(
            request,
            "events/event_list.html",
            {
                "events": Event.objects.select_related(
                    "creator"
                ),
            }
        )


@login_required(login_url="home")
def event_detail(request, pk):
    event = get_object_or_404(
        Event.objects.select_related("creator"),
        pk=pk
    )

    context = {
        "event": event,
        "is_creator": (
            event.creator_id == request.user.pk
        ),
        "user_rsvp": RSVP.objects.filter(
            event=event,
            student=request.user
        ).first(),
        "rsvp_open": (
            event.date_time > timezone.now()
        ),
        "attending_connections": attending_connections(
            request.user,
            event
        ),
    }

    with timezone.override(EVENT_TIME_ZONE):
        return render(
            request,
            "events/event_detail.html",
            context
        )


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def event_create(request):
    with timezone.override(EVENT_TIME_ZONE):
        form = EventForm(
            request.POST or None,
            request.FILES or None
        )

        if request.method == "POST" and form.is_valid():
            event = form.save(commit=False)
            event.creator = request.user
            event.save()

            messages.success(
                request,
                "Your event was posted."
            )

            return redirect(
                "events:detail",
                pk=event.pk
            )

        return render(
            request,
            "events/event_form.html",
            {
                "form": form,
                "editing": False,
            }
        )


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def event_edit(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk
    )

    if event.creator_id != request.user.pk:
        return HttpResponseForbidden(
            "You can only edit events you created."
        )

    with timezone.override(EVENT_TIME_ZONE):
        form = EventForm(
            request.POST or None,
            request.FILES or None,
            instance=event,
            require_future=False,
        )

        if request.method == "POST" and form.is_valid():
            form.save()

            messages.success(
                request,
                "Your event was updated."
            )

            return redirect(
                "events:detail",
                pk=event.pk
            )

        return render(
            request,
            "events/event_form.html",
            {
                "form": form,
                "editing": True,
                "event": event,
            }
        )


@login_required(login_url="home")
@require_POST
def event_delete(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk
    )

    if event.creator_id != request.user.pk:
        return HttpResponseForbidden(
            "You can only delete events you created."
        )

    event.delete()

    messages.success(
        request,
        "Your event was deleted."
    )

    return redirect("events:list")


@login_required(login_url="home")
@require_POST
def event_rsvp(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk
    )

    try:
        _, created = rsvp_to_event(
            request.user,
            event
        )

    except RSVPNotOpen as error:
        messages.error(
            request,
            str(error)
        )

    else:
        if created and event.creator_id != request.user.pk:
            messages.success(
                request,
                "You are attending. "
                "The organizer has been notified."
            )

        elif created:
            messages.success(
                request,
                "You are attending."
            )

        else:
            messages.success(
                request,
                "You are already attending this event."
            )

    return redirect(
        "events:detail",
        pk=event.pk
    )


@login_required(login_url="home")
@require_POST
def event_cancel_rsvp(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk
    )

    if cancel_rsvp(request.user, event):
        messages.success(
            request,
            "Your RSVP was canceled."
        )

    else:
        messages.error(
            request,
            "You do not have an RSVP for this event."
        )

    return redirect(
        "events:detail",
        pk=event.pk
    )
