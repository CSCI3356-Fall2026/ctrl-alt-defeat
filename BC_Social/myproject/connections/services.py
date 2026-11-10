"""The connection rules, in one place.

Every feature that needs to know whether two students may talk (messaging,
Marketplace "Contact Seller", Coffee Chats) should call these functions
instead of querying Connection directly, so the rules stay consistent.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Connection


class ConnectionRuleError(Exception):
    """Raised when an action breaks a connection rule (e.g. accepting someone else's request)."""


# What the viewer sees about another student. Used by the message button and pages.
SELF = "self"
CONNECTED = "connected"
REQUEST_SENT = "request_sent"
REQUEST_RECEIVED = "request_received"
NOT_CONNECTED = "not_connected"


def _pair(a, b):
    return Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a)


def connection_between(a, b):
    """The single Connection row between two students, or None."""
    if a is None or b is None or a.pk == b.pk:
        return None
    return Connection.objects.filter(_pair(a, b)).first()


def are_connected(a, b):
    """True only if the two students have an accepted connection."""
    if a is None or b is None or a.pk == b.pk:
        return False
    return Connection.objects.filter(_pair(a, b), status=Connection.Status.ACCEPTED).exists()


def status_between(viewer, other):
    """How `other` looks to `viewer`: one of the constants above.

    A declined request still shows as "request sent" to the person who sent it,
    so students aren't told they were declined and can't re-send repeatedly.
    """
    if viewer.pk == other.pk:
        return SELF
    connection = connection_between(viewer, other)
    if connection is None:
        return NOT_CONNECTED
    if connection.status == Connection.Status.ACCEPTED:
        return CONNECTED
    if connection.from_user_id == viewer.pk:
        return REQUEST_SENT  # pending, or quietly declined
    if connection.status == Connection.Status.PENDING:
        return REQUEST_RECEIVED
    return NOT_CONNECTED  # viewer declined them earlier; viewer may still send their own request


def send_request(from_user, to_user, listing=None, note=""):
    """Ask to connect. Returns the Connection.

    - If the other student already asked you, this accepts their request.
    - Sending again while pending (or after being declined) changes nothing.
    - If you declined them earlier, your own request replaces that row.
    """
    if from_user.pk == to_user.pk:
        raise ConnectionRuleError("You can't connect with yourself.")
    if not to_user.is_active:
        raise ConnectionRuleError("That account is not active.")

    note = (note or "").strip()[:300]
    with transaction.atomic():
        connection = (
            Connection.objects.select_for_update()
            .filter(_pair(from_user, to_user))
            .first()
        )
        if connection is None:
            return Connection.objects.create(
                from_user=from_user, to_user=to_user, listing=listing, note=note,
            )
        if connection.status == Connection.Status.ACCEPTED:
            return connection
        if connection.from_user_id == from_user.pk:
            return connection  # already pending, or declined: no re-sending
        if connection.status == Connection.Status.PENDING:
            # They asked you first, so asking back means yes.
            return _respond(connection, Connection.Status.ACCEPTED)
        # You declined them before and now you're asking: start a fresh request.
        connection.from_user, connection.to_user = from_user, to_user
        connection.status = Connection.Status.PENDING
        connection.listing, connection.note = listing, note
        connection.created_at, connection.responded_at = timezone.now(), None
        connection.save()
        return connection


def _respond(connection, status):
    connection.status = status
    connection.responded_at = timezone.now()
    connection.save(update_fields=["status", "responded_at"])
    return connection


def _check_incoming(connection, user):
    if connection.to_user_id != user.pk:
        raise ConnectionRuleError("Only the person who received this request can answer it.")
    if connection.status != Connection.Status.PENDING:
        raise ConnectionRuleError("This request has already been answered.")


def accept_request(connection, user):
    _check_incoming(connection, user)
    return _respond(connection, Connection.Status.ACCEPTED)


def decline_request(connection, user):
    _check_incoming(connection, user)
    return _respond(connection, Connection.Status.DECLINED)


def cancel_request(connection, user):
    """The sender withdraws a request that hasn't been accepted."""
    if connection.from_user_id != user.pk or connection.status == Connection.Status.ACCEPTED:
        raise ConnectionRuleError("You can only cancel a request you sent.")
    connection.delete()


def remove_connection(user, other):
    """End an accepted connection. Old messages stay, but no new ones can be sent."""
    deleted, _ = Connection.objects.filter(
        _pair(user, other), status=Connection.Status.ACCEPTED,
    ).delete()
    return deleted > 0


def connect_users(a, b):
    """Connect two students directly, e.g. when a mentor accepts a coffee chat."""
    if a.pk == b.pk:
        raise ConnectionRuleError("You can't connect with yourself.")
    with transaction.atomic():
        connection = Connection.objects.select_for_update().filter(_pair(a, b)).first()
        if connection is None:
            connection = Connection(from_user=a, to_user=b)
        connection.status = Connection.Status.ACCEPTED
        connection.responded_at = timezone.now()
        connection.save()
        return connection


def connections_of(user):
    """Students `user` is connected with, as a User queryset."""
    accepted = Connection.objects.filter(status=Connection.Status.ACCEPTED)
    return get_user_model().objects.filter(
        Q(pk__in=accepted.filter(from_user=user).values("to_user"))
        | Q(pk__in=accepted.filter(to_user=user).values("from_user")),
        is_active=True,
    )


def incoming_requests(user):
    return Connection.objects.filter(
        to_user=user, status=Connection.Status.PENDING,
    ).select_related("from_user", "listing")


def outgoing_requests(user):
    """Requests `user` sent that weren't accepted (declined ones still look pending)."""
    return Connection.objects.filter(from_user=user).exclude(
        status=Connection.Status.ACCEPTED,
    ).select_related("to_user", "listing")


def pending_request_count(user):
    """For notifications (Role 6)."""
    return incoming_requests(user).count()
