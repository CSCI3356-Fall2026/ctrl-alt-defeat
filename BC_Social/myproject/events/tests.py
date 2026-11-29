from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from connections.services import connect_users
from landing.models import UserProfile
from notifications.services import counts_for, rsvp_notices

from .models import Event, RSVP
from .services import RSVPNotOpen, rsvp_to_event


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M")


class EventBackendTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.ada = User.objects.create_user(username="ada@bc.edu", first_name="Ada", last_name="Lovelace")
        self.grace = User.objects.create_user(username="grace@bc.edu", first_name="Grace", last_name="Hopper")
        self.linus = User.objects.create_user(username="linus@bc.edu", first_name="Linus", last_name="Torvalds")
        self.future = timezone.now() + timedelta(days=3)
        self.event = Event.objects.create(
            title="Library Hours Talk",
            date_time=self.future,
            location="O'Neill Library",
            description="A short campus talk.",
            creator=self.ada,
        )

    def test_anonymous_visitors_are_sent_to_login(self):
        for url in (
            reverse("events:list"),
            reverse("events:detail", args=[self.event.pk]),
            reverse("events:create"),
        ):
            response = self.client.get(url)
            self.assertRedirects(response, f"{reverse('home')}?next={url}")
        self.assertEqual(self.client.post(reverse("events:rsvp", args=[self.event.pk])).status_code, 302)

    def test_incomplete_profile_is_still_sent_to_profile(self):
        UserProfile.objects.create(user=self.ada, google_id="ada-google", class_year="", major="")
        self.client.force_login(self.ada)
        response = self.client.get(reverse("events:list"))
        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)

    def test_student_can_create_an_event_as_themselves(self):
        self.client.force_login(self.grace)
        response = self.client.post(reverse("events:create"), {
            "title": "  Night Market  ",
            "date_time": stamp(self.future),
            "location": "  Stokes Lawn  ",
            "description": "  Food and music.  ",
            "creator": self.ada.pk,
        })
        event = Event.objects.get(title="Night Market")
        self.assertRedirects(response, reverse("events:detail", args=[event.pk]))
        self.assertEqual(event.creator, self.grace)
        self.assertEqual(event.location, "Stokes Lawn")
        self.assertEqual(event.description, "Food and music.")

    def test_blank_or_past_events_are_rejected(self):
        self.client.force_login(self.grace)
        for payload in (
            {"title": "   ", "date_time": stamp(self.future), "location": "Hall", "description": "Details"},
            {"title": "Talk", "date_time": stamp(self.future), "location": "  ", "description": "Details"},
            {"title": "Talk", "date_time": stamp(self.future), "location": "Hall", "description": "   "},
            {"title": "Talk", "date_time": stamp(timezone.now() - timedelta(hours=1)), "location": "Hall", "description": "Details"},
        ):
            response = self.client.post(reverse("events:create"), payload)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertEqual(Event.objects.exclude(pk=self.event.pk).count(), 0)

    def test_only_the_creator_can_edit_or_delete(self):
        self.client.force_login(self.grace)
        edit_url = reverse("events:edit", args=[self.event.pk])
        delete_url = reverse("events:delete", args=[self.event.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 403)
        self.assertEqual(self.client.post(edit_url, {
            "title": "Hijacked",
            "date_time": stamp(self.future),
            "location": "Elsewhere",
            "description": "Nope",
        }).status_code, 403)
        self.assertEqual(self.client.post(delete_url).status_code, 403)
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Library Hours Talk")

        self.client.force_login(self.ada)
        edit_page = self.client.get(edit_url)
        self.assertContains(edit_page, "Library Hours Talk")
        self.assertContains(edit_page, f'value="{stamp(self.future)}"')
        response = self.client.post(edit_url, {
            "title": "Library Hours",
            "date_time": stamp(timezone.now() - timedelta(days=1)),
            "location": "O'Neill Library",
            "description": "Updated description.",
        })
        self.assertRedirects(response, reverse("events:detail", args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Library Hours")
        self.assertEqual(self.event.description, "Updated description.")

        self.assertEqual(self.client.get(delete_url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ada)
        self.assertEqual(client.post(delete_url).status_code, 403)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())

        response = self.client.post(delete_url)
        self.assertRedirects(response, reverse("events:list"))
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())

    def test_rsvp_once_cancel_own_and_block_past_events(self):
        self.client.force_login(self.grace)
        url = reverse("events:rsvp", args=[self.event.pk])
        self.assertRedirects(self.client.post(url), reverse("events:detail", args=[self.event.pk]))
        self.assertRedirects(self.client.post(url), reverse("events:detail", args=[self.event.pk]))
        self.assertEqual(RSVP.objects.filter(event=self.event, student=self.grace).count(), 1)
        page = self.client.get(reverse("events:detail", args=[self.event.pk]))
        self.assertContains(page, "You are attending")
        self.assertEqual(page.context["user_rsvp"].student, self.grace)
        self.assertTrue(page.context["is_creator"] is False)

        self.client.force_login(self.linus)
        self.client.post(reverse("events:cancel_rsvp", args=[self.event.pk]))
        self.assertEqual(RSVP.objects.filter(event=self.event).count(), 1)

        self.client.force_login(self.grace)
        self.client.post(reverse("events:cancel_rsvp", args=[self.event.pk]))
        self.assertFalse(RSVP.objects.filter(event=self.event, student=self.grace).exists())

        self.event.date_time = timezone.now() - timedelta(minutes=5)
        self.event.save(update_fields=["date_time"])
        self.client.post(url)
        self.assertFalse(RSVP.objects.filter(event=self.event).exists())
        closed = self.client.get(reverse("events:detail", args=[self.event.pk]))
        self.assertContains(closed, "RSVP is closed because this event has started.")
        with self.assertRaises(RSVPNotOpen):
            rsvp_to_event(self.grace, self.event)

    def test_detail_lists_only_accepted_connections_who_are_attending(self):
        connect_users(self.grace, self.linus)
        RSVP.objects.create(event=self.event, student=self.linus)
        RSVP.objects.create(event=self.event, student=self.ada)
        self.client.force_login(self.grace)
        response = self.client.get(reverse("events:detail", args=[self.event.pk]))
        self.assertContains(response, "Linus Torvalds")
        self.assertContains(response, "Organizer: Ada Lovelace")
        self.assertEqual(list(response.context["attending_connections"]), [self.linus])

    def test_new_rsvp_notifies_the_creator_once_and_links_to_the_event(self):
        self.client.force_login(self.grace)
        self.client.post(reverse("events:rsvp", args=[self.event.pk]))
        self.client.post(reverse("events:rsvp", args=[self.event.pk]))
        self.client.force_login(self.ada)
        self.client.post(reverse("events:rsvp", args=[self.event.pk]))

        notices = list(rsvp_notices(self.ada))
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].student, self.grace)
        self.assertEqual(notices[0].event, self.event)
        self.assertEqual(counts_for(self.ada)["rsvp_notice_count"], 1)
        self.assertEqual(counts_for(self.ada)["notification_count"], 1)

        self.client.force_login(self.ada)
        response = self.client.get(reverse("notifications:index"))
        detail_url = reverse("events:detail", args=[self.event.pk])
        self.assertContains(response, "Grace Hopper RSVP")
        self.assertContains(response, "Library Hours Talk")
        self.assertContains(response, f'href="{detail_url}"')
        self.assertNotContains(response, "Ada Lovelace RSVP")

        self.client.force_login(self.grace)
        self.client.post(reverse("events:cancel_rsvp", args=[self.event.pk]))
        self.assertEqual(rsvp_notices(self.ada).count(), 0)
