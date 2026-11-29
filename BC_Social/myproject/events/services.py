"""Event rules that do not belong in the template.

A new RSVP is the notification. The notifications page reads these rows, so a
repeated RSVP cannot create a second notice, and canceling removes it.
"""
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from connections.services import connections_of

from .models import RSVP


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


def attending_connections(viewer, event):
    """Accepted connections of `viewer` who have RSVP'd. No one else is included."""
    if viewer is None or not getattr(viewer, "is_authenticated", False):
        return get_user_model().objects.none()
    return (
        get_user_model()
        .objects.filter(
            pk__in=event.rsvps.filter(student__in=connections_of(viewer)).values("student_id"),
            is_active=True,
        )
        .order_by("first_name", "last_name", "pk")
    )
