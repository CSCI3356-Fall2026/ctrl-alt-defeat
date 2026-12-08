
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth import get_user_model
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

from connections.services import connections_of

from .forms import EventForm
from .models import Event, EventAdminInvite, RSVP
from .services import (
    EventAdminError,
    EventUpdateError,
    RSVPNotOpen,
    accept_invite,
    can_manage_event,
    cancel_invite,
    cancel_rsvp,
    decline_invite,
    event_attendees,
    invite_admin,
    mark_event_updates_seen,
    post_event_message,
    record_event_change,
    remove_admin,
    rsvp_to_event,
    search_students,
    with_going_counts,
    with_attendance,
    with_unseen_updates,
    attendance_for,
)


EVENT_TIME_ZONE = ZoneInfo("America/New_York")


def _event_day(raw):
    """A calendar day from the filter, or None when the field is blank or invalid."""
    try:
        return datetime.strptime((raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _display_name(user):
    return (
        (user.get_full_name() or "").strip()
        or "BC student"
    )


@login_required(login_url="home")
def event_list(request):
    mine = request.GET.get("mine") == "1"
    when = request.GET.get("when", "")
    if when not in {"past", "upcoming"}:
        when = ""
    selected_date = _event_day(request.GET.get("date", ""))

    events = Event.objects.select_related("creator", "club")
    now = timezone.now()
    if mine:
        events = events.filter(creator=request.user)
    if when == "past":
        events = events.filter(date_time__lte=now).order_by("-date_time")
    elif when == "upcoming":
        events = events.filter(date_time__gt=now)
    if selected_date is not None:
        start = datetime.combine(selected_date, time.min, tzinfo=EVENT_TIME_ZONE)
        events = events.filter(date_time__gte=start, date_time__lt=start + timedelta(days=1))

    with timezone.override(EVENT_TIME_ZONE):
        return render(
            request,
            "events/event_list.html",
            {
                "events": with_unseen_updates(with_attendance(events, request.user), request.user),
                "mine": mine,
                "when": when,
                "selected_date": selected_date.isoformat() if selected_date else "",
                "filters_on": mine or bool(when) or selected_date is not None,
            },
        )


@login_required(login_url="home")
def event_detail(request, pk):
    event = get_object_or_404(
        with_going_counts(
            Event.objects.select_related(
                "creator",
                "club",
            )
        ),
        pk=pk,
    )

    is_creator = (
        event.creator_id == request.user.pk
    )

    if is_creator:
        # The host is looking at the event, so its RSVP notices are seen.
        RSVP.objects.filter(event=event, seen_by_host=False).update(seen_by_host=True)

    can_manage = can_manage_event(
        request.user,
        event,
    )

    can_manage_admins = (
        is_creator
        and event.club_id is None
    )

    # Delivery 6: Find accepted connections
    # who have RSVP'd to this event.
    attending_connections = (
        connections_of(request.user)
        .filter(event_rsvps__event=event)
        .order_by(
            "first_name",
            "last_name",
            "pk",
        )
        .distinct()
    )

    context = {
        "event": event,
        "is_creator": is_creator,
        "can_manage": can_manage,
        "can_manage_admins": can_manage_admins,

        "user_rsvp": RSVP.objects.filter(
            event=event,
            student=request.user,
        ).first(),

        "rsvp_open": (
            event.date_time > timezone.now()
        ),

        "attending_connections": (
            attending_connections
        ),

        # Total going, your connections by name, everyone else counted only.
        "attendance": attendance_for(request.user, event),
        "updates": event.updates.select_related("author"),
    }
    mark_event_updates_seen(request.user, event)

    # Only the original event creator
    # receives the full attendee list.
    if is_creator:
        context["attendees"] = (
            event_attendees(event)
        )

    # Event admin invitations are
    # available for individual events.
    if can_manage_admins:
        query = request.GET.get(
            "admin_q", ""
        ).strip()

        invites = {
            invite.student_id: invite
            for invite in event.admin_invites.all()
        }

        context.update({
            "admin_query": query,

            "admin_results": [
                {
                    "person": person,
                    "invite": invites.get(
                        person.pk
                    ),
                }
                for person in search_students(
                    request.user,
                    query,
                )[:20]
                if person.pk != event.creator_id
            ],

            "pending_invites": (
                event.admin_invites.filter(
                    status=EventAdminInvite.Status.PENDING
                ).select_related("student")
            ),

            "accepted_admins": (
                event.admin_invites.filter(
                    status=EventAdminInvite.Status.ACCEPTED
                ).select_related("student")
            ),
        })

    with timezone.override(EVENT_TIME_ZONE):
        return render(
            request,
            "events/event_detail.html",
            context,
        )


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def event_create(request):
    with timezone.override(EVENT_TIME_ZONE):
        form = EventForm(
            request.POST or None,
            request.FILES or None,
            user=request.user,
        )

        if request.method == "POST" and form.is_valid():
            event = form.save(commit=False)
            event.creator = request.user
            event.save()

            messages.success(
                request,
                "Your event was posted.",
            )

            return redirect(
                "events:detail",
                pk=event.pk,
            )

        return render(
            request,
            "events/event_form.html",
            {
                "form": form,
                "editing": False,
            },
        )


@login_required(login_url="home")
@require_http_methods(["GET", "POST"])
def event_edit(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk,
    )

    if not can_manage_event(
        request.user,
        event,
    ):
        return HttpResponseForbidden(
            "You do not have permission to edit this event."
        )

    before = {
        "title": event.title,
        "date_time": event.date_time,
        "location": event.location,
        "description": event.description,
    }
    with timezone.override(EVENT_TIME_ZONE):
        form = EventForm(
            request.POST or None,
            request.FILES or None,
            instance=event,
            require_future=False,
            user=request.user,
        )

        if request.method == "POST" and form.is_valid():
            form.save()
            record_event_change(request.user, event, before)

            messages.success(
                request,
                "Your event was updated.",
            )

            return redirect(
                "events:detail",
                pk=event.pk,
            )

        return render(
            request,
            "events/event_form.html",
            {
                "form": form,
                "editing": True,
                "event": event,
            },
        )


@login_required(login_url="home")
@require_POST
def event_delete(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk,
    )

    if not can_manage_event(
        request.user,
        event,
    ):
        return HttpResponseForbidden(
            "You do not have permission to delete this event."
        )

    event.delete()

    messages.success(
        request,
        "Your event was deleted.",
    )

    return redirect("events:list")


@login_required(login_url="home")
@require_POST
def event_message(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if not can_manage_event(request.user, event):
        return HttpResponseForbidden("Only a host can message people coming to this event.")
    try:
        post_event_message(request.user, event, request.POST.get("content", ""))
    except EventUpdateError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Your update was sent.")
    return redirect("events:detail", pk=event.pk)


@login_required(login_url="home")
@require_POST
def event_rsvp(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk,
    )

    try:
        _, created = rsvp_to_event(
            request.user,
            event,
        )

    except RSVPNotOpen as error:
        messages.error(
            request,
            str(error),
        )

    else:
        if created and event.creator_id != request.user.pk:
            messages.success(
                request,
                "You are attending. "
                "The organizer has been notified.",
            )

        elif created:
            messages.success(
                request,
                "You are attending.",
            )

        else:
            messages.success(
                request,
                "You are already attending this event.",
            )

    return redirect(
        "events:detail",
        pk=event.pk,
    )


@login_required(login_url="home")
@require_POST
def event_cancel_rsvp(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk,
    )

    if cancel_rsvp(
        request.user,
        event,
    ):
        messages.success(
            request,
            "Your RSVP was canceled.",
        )

    else:
        messages.error(
            request,
            "You do not have an RSVP for this event.",
        )

    return redirect(
        "events:detail",
        pk=event.pk,
    )


def _creator_event(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk,
    )

    if event.club_id is not None:
        return event, HttpResponseForbidden(
            "Club events are managed by club administrators."
        )

    if event.creator_id != request.user.pk:
        return event, HttpResponseForbidden(
            "Only the event creator can manage admins for this event."
        )

    return event, None


@login_required(login_url="home")
@require_POST
def event_invite_admin(request, pk):
    event, denied = _creator_event(
        request,
        pk,
    )

    if denied is not None:
        return denied

    student = get_object_or_404(
        get_user_model(),
        pk=request.POST.get("student") or 0,
    )

    try:
        invite_admin(
            request.user,
            event,
            student,
        )

    except EventAdminError as error:
        messages.error(
            request,
            str(error),
        )

    else:
        messages.success(
            request,
            f"Invite sent to {_display_name(student)}.",
        )

    return redirect(
        "events:detail",
        pk=event.pk,
    )


@login_required(login_url="home")
@require_POST
def event_accept_admin(request, invite_id):
    invite = get_object_or_404(
        EventAdminInvite,
        pk=invite_id,
    )

    if invite.student_id != request.user.pk:
        return HttpResponseForbidden(
            "Only the invited student can accept this invite."
        )

    try:
        accept_invite(
            invite,
            request.user,
        )

    except EventAdminError as error:
        messages.error(
            request,
            str(error),
        )
        return redirect(
            "notifications:index"
        )

    messages.success(
        request,
        "You can now edit this event.",
    )

    return redirect(
        "events:detail",
        pk=invite.event_id,
    )


@login_required(login_url="home")
@require_POST
def event_decline_admin(request, invite_id):
    invite = get_object_or_404(
        EventAdminInvite,
        pk=invite_id,
    )

    if invite.student_id != request.user.pk:
        return HttpResponseForbidden(
            "Only the invited student can decline this invite."
        )

    try:
        decline_invite(
            invite,
            request.user,
        )

    except EventAdminError as error:
        messages.error(
            request,
            str(error),
        )

    else:
        messages.success(
            request,
            "Event admin invite declined.",
        )

    return redirect(
        "notifications:index"
    )


@login_required(login_url="home")
@require_POST
def event_cancel_admin(request, invite_id):
    invite = get_object_or_404(
        EventAdminInvite.objects.select_related(
            "event"
        ),
        pk=invite_id,
    )

    if invite.event.creator_id != request.user.pk:
        return HttpResponseForbidden(
            "Only the event creator can cancel an invite."
        )

    event_id = invite.event_id

    try:
        cancel_invite(
            request.user,
            invite,
        )

    except EventAdminError as error:
        messages.error(
            request,
            str(error),
        )

    else:
        messages.success(
            request,
            "The invite was canceled.",
        )

    return redirect(
        "events:detail",
        pk=event_id,
    )


@login_required(login_url="home")
@require_POST
def event_remove_admin(request, invite_id):
    invite = get_object_or_404(
        EventAdminInvite.objects.select_related(
            "event",
            "student",
        ),
        pk=invite_id,
    )

    if invite.event.creator_id != request.user.pk:
        return HttpResponseForbidden(
            "Only the event creator can remove an admin."
        )

    event_id = invite.event_id
    name = _display_name(
        invite.student
    )

    try:
        remove_admin(
            request.user,
            invite,
        )

    except EventAdminError as error:
        messages.error(
            request,
            str(error),
        )

    else:
        messages.success(
            request,
            f"{name} is no longer an admin.",
        )

    return redirect(
        "events:detail",
        pk=event_id,
    )
