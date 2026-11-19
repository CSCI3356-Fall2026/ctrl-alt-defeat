"""
Coffee Chats: Eagle Bridge's special feature.

Upperclassmen (juniors and seniors) can opt in to be listed as mentors and
share their internship / job history. Underclassmen browse the list, filter
it by industry and major, and send a short coffee chat request. If the
mentor accepts, the two students message each other to pick a time.
"""
from datetime import date

from django.conf import settings
from django.db import models
from django.db.models import Q


def current_senior_class_year(today=None):
    """Graduation year of this year's seniors.

    The academic year flips in August: in fall 2026 the seniors are the
    class of 2027.
    """
    today = today or date.today()
    return today.year + 1 if today.month >= 8 else today.year


class Industry(models.TextChoices):
    CONSULTING = "consulting", "Consulting"
    FINANCE = "finance", "Finance & Banking"
    TECH = "tech", "Technology"
    HEALTHCARE = "healthcare", "Healthcare & Life Sciences"
    MARKETING = "marketing", "Marketing & Media"
    NONPROFIT = "nonprofit", "Nonprofit & Government"
    EDUCATION = "education", "Education"
    RESEARCH = "research", "Research"
    LAW = "law", "Law"
    OTHER = "other", "Other"


class MentorProfile(models.Model):
    """An upperclassman who has opted in to Coffee Chats."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mentor_profile",
    )
    class_year = models.PositiveSmallIntegerField(
        help_text="Graduation year, e.g. 2027"
    )
    majors = models.CharField(
        max_length=200,
        help_text="Up to two majors, separated by a comma",
    )
    happy_to_talk_about = models.TextField(
        blank=True,
        help_text="Topics this mentor is happy to chat about",
    )
    availability = models.TextField(blank=True, max_length=500, help_text="When and how you prefer to meet")
    is_opted_in = models.BooleanField(
        default=True,
        help_text="Shown on the Coffee Chats page",
    )
    accepting_requests = models.BooleanField(
        default=True,
        help_text="Turn off to pause new requests without leaving the list",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["class_year", "user__last_name", "user__first_name"]

    def __str__(self):
        return f"{self.display_name} ('{str(self.class_year)[-2:]})"

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def initials(self):
        parts = self.display_name.split()
        return "".join(p[0] for p in parts[:2]).upper()

    @property
    def major_list(self):
        return [m.strip() for m in self.majors.split(",") if m.strip()]

    @property
    def is_upperclassman(self):
        """Juniors and seniors only (seniors' year or the year after)."""
        return self.class_year in (current_senior_class_year(), current_senior_class_year() + 1)


class Experience(models.Model):
    """An internship or job a mentor has had."""

    mentor = models.ForeignKey(
        MentorProfile,
        on_delete=models.CASCADE,
        related_name="experiences",
    )
    company = models.CharField(max_length=120)
    role = models.CharField(max_length=120)
    industry = models.CharField(max_length=20, choices=Industry.choices)
    term = models.CharField(
        max_length=40,
        help_text='When it happened, e.g. "Summer 2026"',
    )

    class Meta:
        ordering = ["id"]  # in the order the mentor added them (newest first by convention)

    def __str__(self):
        return f"{self.role} at {self.company} ({self.term})"


class CoffeeChatRequest(models.Model):
    """A student asking a mentor for a coffee chat.

    Accepted requests let the two students message each other, where they
    agree on a time. Mentor acceptance connects the students and starts
    their shared conversation.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="coffee_chat_requests_sent",
    )
    mentor = models.ForeignKey(
        MentorProfile,
        on_delete=models.CASCADE,
        related_name="requests_received",
    )
    note = models.TextField(
        max_length=500,
        help_text="What the student would like to talk about",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Anti-spam rule: one pending request per student per mentor.
            models.UniqueConstraint(
                fields=["student", "mentor"],
                condition=Q(status="pending"),
                name="one_pending_request_per_mentor",
            )
        ]

    def __str__(self):
        return f"{self.student} -> {self.mentor} ({self.status})"
