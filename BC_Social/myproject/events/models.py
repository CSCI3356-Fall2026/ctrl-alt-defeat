
from django.conf import settings
from django.db import models


class Event(models.Model):
    title = models.CharField(max_length=200)
    date_time = models.DateTimeField()
    location = models.CharField(max_length=255)
    description = models.TextField()

    image = models.ImageField(
        upload_to="events/photos/",
        blank=True,
    )

    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_events",
    )

    club = models.ForeignKey(
    "clubs.Club",
    on_delete=models.CASCADE,
    related_name="events",
    null=True,
    blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["date_time"]

    def __str__(self):
        return self.title


class RSVP(models.Model):
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="rsvps",
    )

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="event_rsvps",
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    # The host has seen this RSVP (on the event page or the notifications
    # page), so it no longer counts as a new notification.
    seen_by_host = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "student"],
                name="unique_event_student_rsvp",
            )
        ]

    def __str__(self):
        return f"{self.student} — {self.event.title}"


class EventAdminInvite(models.Model):
    """A creator's invitation for one student to help manage one event.

    Admin access exists only while the status is accepted. The event's
    creator stays the owner and is never stored as an invite.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="admin_invites",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="event_admin_invites",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "student"],
                name="unique_event_admin_invite",
            ),
        ]

    def __str__(self):
        return f"{self.student} → {self.event.title} ({self.status})"


class EventUpdate(models.Model):
    """A change or a host message shown on the event page."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="event_updates",
    )
    summary = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.event.title}: {self.summary[:40]}"


class EventUpdateSeen(models.Model):
    """When an RSVP'd student last opened the event, used to clear the Updated mark."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="update_seen")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="event_update_seen",
    )
    last_seen_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "user"], name="one_event_update_seen"),
        ]
