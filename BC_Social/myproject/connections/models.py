"""Connections between students (Critical Requirement 4).

A Connection row is created when one student sends a request. It moves from
pending to accepted or declined. Only accepted connections can message each
other (see connections.services.are_connected).
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Connection(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connections_sent",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connections_received",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    # Optional context: the listing a buyer asked about with "Contact Seller".
    listing = models.ForeignKey(
        "marketplace.Listing",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="connection_requests",
    )
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            # One row per direction. The opposite direction is checked in
            # services.send_request, so a pair only ever has one row.
            models.UniqueConstraint(
                fields=["from_user", "to_user"],
                name="one_connection_per_pair",
            ),
            models.CheckConstraint(
                condition=~Q(from_user=F("to_user")),
                name="no_self_connection",
            ),
        ]

    def __str__(self):
        return f"{self.from_user} -> {self.to_user} ({self.status})"

    def involves(self, user):
        return user.pk in (self.from_user_id, self.to_user_id)

    def other_user(self, user):
        return self.to_user if user.pk == self.from_user_id else self.from_user
