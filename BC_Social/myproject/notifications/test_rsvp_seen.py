"""RSVP notices clear once the host has seen them."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event, RSVP
from landing.models import UserProfile

from .services import counts_for, mark_rsvps_seen, rsvp_notices


class RsvpNoticeClearingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.host = User.objects.create_user(username="host@bc.edu", first_name="Hana", last_name="Host")
        UserProfile.objects.create(user=self.host, google_id="host", class_year="2027", major="CS")
        self.guests = [
            User.objects.create_user(username=f"g{i}@bc.edu", first_name=f"Guest{i}", last_name="G")
            for i in range(4)
        ]
        soon = timezone.now() + timedelta(days=2)
        self.event = Event.objects.create(
            title="Trivia Night", date_time=soon, location="Corcoran Commons",
            description="Teams of four.", creator=self.host,
        )
        self.other_event = Event.objects.create(
            title="Study Break", date_time=soon, location="Bapst",
            description="Snacks.", creator=self.host,
        )
        for guest in self.guests:
            RSVP.objects.create(event=self.event, student=guest)
        RSVP.objects.create(event=self.other_event, student=self.guests[0])
        self.client.force_login(self.host)

    def test_four_rsvps_count_until_seen(self):
        self.assertEqual(counts_for(self.host)["rsvp_notice_count"], 5)

    def test_notifications_page_shows_them_once_then_clears(self):
        first = self.client.get(reverse("notifications:index"))
        self.assertContains(first, "Guest0 G RSVP")
        self.assertContains(first, "Trivia Night")
        self.assertContains(first, f'href="{reverse("events:detail", args=[self.event.pk])}"')
        # The sidebar on that same page already reflects the cleared state.
        self.assertEqual(first.context["notification_count"], 0)
        self.assertEqual(counts_for(self.host)["rsvp_notice_count"], 0)

        again = self.client.get(reverse("notifications:index"))
        self.assertContains(again, "No new RSVPs to your events.")

    def test_opening_the_event_clears_only_that_events_rsvps(self):
        self.client.get(reverse("events:detail", args=[self.event.pk]))
        remaining = list(rsvp_notices(self.host))
        self.assertEqual([r.event for r in remaining], [self.other_event])

    def test_a_guest_opening_the_event_does_not_clear_the_hosts_notices(self):
        self.client.force_login(self.guests[1])
        self.client.get(reverse("events:detail", args=[self.event.pk]))
        self.assertEqual(rsvp_notices(self.host).count(), 5)

    def test_a_new_rsvp_after_clearing_is_new_again(self):
        mark_rsvps_seen(self.host)
        late = get_user_model().objects.create_user(username="late@bc.edu", first_name="Late", last_name="L")
        RSVP.objects.create(event=self.event, student=late)
        self.assertEqual([r.student for r in rsvp_notices(self.host)], [late])

    def test_sidebar_link_names_what_it_counts(self):
        page = self.client.get(reverse("events:list")).content.decode()
        sidebar = page.split('<aside class="eb-sidebar">')[1].split("</aside>")[0]
        link = sidebar.split('href="/notifications/"')[1].split("</a>")[0]
        self.assertIn("Notifications", link)
        self.assertIn(">5<", link)
