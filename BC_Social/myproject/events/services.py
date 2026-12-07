"""Event rules that do not belong in the template.

A new RSVP is the notification. The notifications page reads these rows, so a
repeated RSVP cannot create a second notice, and canceling removes it.

An event admin invite works the same way: the row is the notice, and admin
access exists only after the invited student accepts it.
"""
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import Event, EventAdminInvite, RSVP
from clubs.models import ClubMembership


class RSVPNotOpen(Exception):
    """The event has started, so a new RSVP cannot be saved."""


def rsvp_to_event(student, event):
    """Save one RSVP for this student. A repeat returns the existing row."""
    if event.date_time <= timezone.now():
        raise RSVPNotOpen("This event has already started, so RSVP is closed.")
    try:
        with transaction.atomic():
            rsvp, created = RSVP.objects.get_or_create(event=event, student=student)
    except IntegrityError:
        rsvp = RSVP.objects.get(event=event, student=student)
        created = False
    return rsvp, created


def cancel_rsvp(student, event):
    """Remove only this student's RSVP. Returns True when a row was deleted."""
    deleted, _ = RSVP.objects.filter(event=event, student=student).delete()
    return deleted > 0


class EventAdminError(Exception):
    """Raised when an admin invite breaks a rule."""


def with_going_counts(queryset=None):
    """Annotate each event with going_count, the number of RSVP rows."""
    if queryset is None:
        queryset = Event.objects.all()
    return queryset.annotate(going_count=Count("rsvps"))


def with_attendance(queryset, viewer):
    """Annotate events with going_count (everyone) and friends_going (viewer's connections)."""
    from connections.services import connections_of
    friend_ids = connections_of(viewer).values("pk")
    return queryset.annotate(
        going_count=Count("rsvps", distinct=True),
        friends_going=Count("rsvps", filter=Q(rsvps__student__in=friend_ids), distinct=True),
    )


def attendance_for(viewer, event):
    """Who's going, as the viewer may see it.

    Everyone sees the total. Accepted connections are named; everyone else is
    only counted, so their names stay private.
    """
    from connections.services import connections_of
    going_ids = set(event.rsvps.values_list("student_id", flat=True))
    you_going = viewer.pk in going_ids
    friends = list(
        connections_of(viewer)
        .filter(pk__in=going_ids)
        .select_related("profile")
        .order_by("first_name", "last_name", "pk")
    )
    total = len(going_ids)
    return {
        "total": total,
        "you_going": you_going,
        "friends": friends,
        "others": total - len(friends) - (1 if you_going else 0),
    }


def event_attendees(event):
    """Students with an RSVP, in display order. Names only; no profile data."""
    return (
        get_user_model()
        .objects.filter(event_rsvps__event=event)
        .order_by("first_name", "last_name", "pk")
    )


def can_manage_event(user, event):
    """Check whether the user can manage an event."""

    if user is None or not getattr(user, "is_authenticated", False):
        return False

    # Club Event: only current club admins can manage it
    if event.club_id:
        return ClubMembership.objects.filter(
            club_id=event.club_id,
            user=user,
            role="admin",
        ).exists()

    # Individual Event: the creator can manage it
    if user.pk == event.creator_id:
        return True

    # Individual Event: accepted event admins can manage it
    return EventAdminInvite.objects.filter(
        event=event,
        student=user,
        status=EventAdminInvite.Status.ACCEPTED,
    ).exists()


def search_students(viewer, query):
    """Active students matching a name or email, using the connections search."""
    people = (
        get_user_model()
        .objects.filter(is_active=True, is_staff=False)
        .exclude(pk=viewer.pk)
        .order_by("first_name", "last_name", "pk")
    )
    query = (query or "").strip()
    if not query:
        return people.none()
    return people.filter(
        Q(first_name__icontains=query)
        | Q(last_name__icontains=query)
        | Q(email__icontains=query)
        | Q(username__icontains=query)
    )


def _eligible_student(event, student):
    if student.pk == event.creator_id:
        raise EventAdminError("You can't invite yourself.")
    if not student.is_active or student.is_staff:
        raise EventAdminError("That student can't be invited.")


def invite_admin(creator, event, student):
    """Ask a student to manage this event. Access starts only after they accept."""

    if event.club_id:
        raise EventAdminError(
            "Club events are managed by club administrators."
        )
    if creator.pk != event.creator_id:
        raise EventAdminError("Only the event creator can invite an admin.")
    _eligible_student(event, student)
    try:
        with transaction.atomic():
            invite = (
                EventAdminInvite.objects.select_for_update()
                .filter(event=event, student=student)
                .first()
            )
            if invite is None:
                return EventAdminInvite.objects.create(event=event, student=student)
            if invite.status == EventAdminInvite.Status.PENDING:
                raise EventAdminError("That student already has a pending invite.")
            if invite.status == EventAdminInvite.Status.ACCEPTED:
                raise EventAdminError("That student is already an admin of this event.")
            invite.status = EventAdminInvite.Status.PENDING
            invite.responded_at = None
            invite.save(update_fields=["status", "responded_at"])
            return invite
    except IntegrityError:
        invite = EventAdminInvite.objects.get(event=event, student=student)
        if invite.status == EventAdminInvite.Status.PENDING:
            raise EventAdminError("That student already has a pending invite.")
        if invite.status == EventAdminInvite.Status.ACCEPTED:
            raise EventAdminError("That student is already an admin of this event.")
        invite.status = EventAdminInvite.Status.PENDING
        invite.responded_at = None
        invite.save(update_fields=["status", "responded_at"])
        return invite


def _pending_for_student(invite, student):
    if invite.student_id != student.pk:
        raise EventAdminError("Only the invited student can answer this invite.")
    if invite.status != EventAdminInvite.Status.PENDING:
        raise EventAdminError("This invite has already been answered.")


def accept_invite(invite, student):
    _pending_for_student(invite, student)
    invite.status = EventAdminInvite.Status.ACCEPTED
    invite.responded_at = timezone.now()
    invite.save(update_fields=["status", "responded_at"])
    return invite


def decline_invite(invite, student):
    _pending_for_student(invite, student)
    invite.status = EventAdminInvite.Status.DECLINED
    invite.responded_at = timezone.now()
    invite.save(update_fields=["status", "responded_at"])
    return invite


def cancel_invite(creator, invite):
    """Withdraw a pending invite. The student is not told they were declined."""
    if creator.pk != invite.event.creator_id:
        raise EventAdminError("Only the event creator can cancel an invite.")
    if invite.status != EventAdminInvite.Status.PENDING:
        raise EventAdminError("Only a pending invite can be canceled.")
    invite.delete()


def remove_admin(creator, invite):
    """End an accepted admin's access to this event."""
    if creator.pk != invite.event.creator_id:
        raise EventAdminError("Only the event creator can remove an admin.")
    if invite.status != EventAdminInvite.Status.ACCEPTED:
        raise EventAdminError("That student is not an admin of this event.")
    invite.delete()
