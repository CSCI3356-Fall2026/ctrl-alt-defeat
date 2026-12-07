from django.conf import settings
from django.db import models


class Club(models.Model):

    CATEGORY_CHOICES = [
        ("academic", "Academic"),
        ("sports", "Sports"),
        ("arts", "Arts"),
        ("social", "Social"),
        ("other", "Other"),
    ]

    name = models.CharField(max_length=100)

    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES
    )

    description = models.TextField(max_length=1000)

    image = models.ImageField(
        upload_to="club_images/",
        blank=True
    )

    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_clubs"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class ClubMembership(models.Model):

    ROLE_CHOICES = [
        ("admin", "Admin"),
        ("member", "Member"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_memberships"
    )

    club = models.ForeignKey(
        Club,
        on_delete=models.CASCADE,
        related_name="memberships"
    )

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        default="member"
    )

    joined_at = models.DateTimeField(auto_now_add=True)

    # Joined clubs show on the student's profile automatically. A student can
    # hide one; it then also stays off the club's public member list.
    show_on_profile = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "club"],
                name="unique_club_membership"
            )
        ]

    def __str__(self):
        return f"{self.user} - {self.club.name}"


class ClubMessage(models.Model):
    """One message in a club's group chat. Only current members can read or post."""

    club = models.ForeignKey(
        Club,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_messages",
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["club", "created_at"])]

    def __str__(self):
        return f"{self.sender} in {self.club.name}"


class ClubChatRead(models.Model):
    """When this member last opened the club chat. Used to count unread messages."""

    club = models.ForeignKey(
        Club,
        on_delete=models.CASCADE,
        related_name="chat_reads",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_chat_reads",
    )
    last_read_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["club", "user"],
                name="one_club_chat_read",
            )
        ]