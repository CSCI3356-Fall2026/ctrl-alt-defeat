import io
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from PIL import Image
from django.urls import reverse
from django.utils import timezone

from landing.models import UserProfile
from notifications.services import counts_for, rsvp_notices

from .models import Event, EventAdminInvite, RSVP
from .services import RSVPNotOpen, rsvp_to_event


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M")


def tiny_image(fmt):
    buffer = io.BytesIO()
    Image.new("RGB", (1, 1), (128, 0, 0)).save(buffer, format=fmt)
    return SimpleUploadedFile(f"poster.{fmt.lower()}", buffer.getvalue(), content_type=f"image/{fmt.lower()}")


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

    def test_saving_an_edit_keeps_the_existing_photo(self):
        self.event.image.save("poster.png", tiny_image("PNG"), save=True)
        self.client.force_login(self.ada)
        url = reverse("events:edit", args=[self.event.pk])
        response = self.client.post(url, {
            "title": "Library Hours Talk",
            "date_time": stamp(self.future),
            "location": "O'Neill Library",
            "description": "Updated without a new photo.",
        })
        self.assertRedirects(response, reverse("events:detail", args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertEqual(self.event.description, "Updated without a new photo.")
        self.assertTrue(self.event.image.name)

        gif = tiny_image("GIF")
        rejected = self.client.post(url, {
            "title": "Library Hours Talk",
            "date_time": stamp(self.future),
            "location": "O'Neill Library",
            "description": "Updated without a new photo.",
            "image": gif,
        })
        self.assertEqual(rejected.status_code, 200)
        self.assertIn("image", rejected.context["form"].errors)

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
        self.assertContains(closed, "this event has already started.")
        with self.assertRaises(RSVPNotOpen):
            rsvp_to_event(self.grace, self.event)

    def test_going_count_is_visible_and_follows_real_rsvps(self):
        self.client.force_login(self.linus)
        detail = reverse("events:detail", args=[self.event.pk])
        listing = self.client.get(reverse("events:list"))
        self.assertContains(listing, "0 going")
        self.assertContains(self.client.get(detail), "0 going")

        self.client.force_login(self.grace)
        self.client.post(reverse("events:rsvp", args=[self.event.pk]))
        self.client.post(reverse("events:rsvp", args=[self.event.pk]))
        self.assertEqual(RSVP.objects.filter(event=self.event).count(), 1)
        page = self.client.get(detail)
        self.assertContains(page, "1 going")
        self.assertNotContains(page, "Connections Attending")
        self.assertNotIn("attendees", page.context)

        self.client.post(reverse("events:cancel_rsvp", args=[self.event.pk]))
        self.assertContains(self.client.get(detail), "0 going")
        self.assertContains(self.client.get(reverse("events:list")), "0 going")

    def test_only_the_creator_sees_attendee_names(self):
        quiet = get_user_model().objects.create_user(username="hidden@bc.edu", email="hidden@bc.edu")
        RSVP.objects.create(event=self.event, student=self.linus)
        RSVP.objects.create(event=self.event, student=quiet)
        detail = reverse("events:detail", args=[self.event.pk])

        self.client.force_login(self.grace)
        hidden = self.client.get(detail)
        self.assertContains(hidden, "2 going")
        self.assertNotContains(hidden, "Linus Torvalds")
        self.assertNotContains(hidden, "hidden@bc.edu")
        self.assertNotContains(hidden, "Attendees")
        self.assertNotIn("attendees", hidden.context)

        self.client.force_login(self.ada)
        visible = self.client.get(detail)
        self.assertContains(visible, "Attendees")
        self.assertContains(visible, "Linus Torvalds")
        self.assertContains(visible, "BC student")
        self.assertNotContains(visible, "hidden@bc.edu")
        self.assertEqual(list(visible.context["attendees"]), [quiet, self.linus])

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


class EventAdminTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.ada = User.objects.create_user(username="ada@bc.edu", first_name="Ada", last_name="Lovelace")
        self.grace = User.objects.create_user(username="grace@bc.edu", email="grace@bc.edu", first_name="Grace", last_name="Hopper")
        self.linus = User.objects.create_user(username="linus@bc.edu", first_name="Linus", last_name="Torvalds")
        self.event = Event.objects.create(
            title="Library Hours Talk",
            date_time=timezone.now() + timedelta(days=3),
            location="O'Neill Library",
            description="A short campus talk.",
            creator=self.ada,
        )
        self.other = Event.objects.create(
            title="Other Night",
            date_time=timezone.now() + timedelta(days=4),
            location="Stokes",
            description="A different event.",
            creator=self.ada,
        )
        self.detail = reverse("events:detail", args=[self.event.pk])
        self.invite_url = reverse("events:invite_admin", args=[self.event.pk])

    def invite(self, student):
        self.client.force_login(self.ada)
        return self.client.post(self.invite_url, {"student": student.pk})

    def test_invite_starts_pending_and_admin_access_waits_for_acceptance(self):
        self.client.force_login(self.linus)
        self.assertNotContains(self.client.get(self.detail + "?admin_q=Grace"), "Grace Hopper")
        self.assertNotIn("admin_results", self.client.get(self.detail).context)

        self.client.force_login(self.ada)
        found = self.client.get(self.detail + "?admin_q=Grace")
        self.assertContains(found, "Grace Hopper")
        self.assertContains(found, "Invite")

        self.assertEqual(self.client.get(self.invite_url).status_code, 405)
        self.invite(self.grace)
        self.assertEqual(EventAdminInvite.objects.filter(event=self.event, student=self.grace).count(), 1)
        again = self.invite(self.grace)
        self.assertEqual(again.status_code, 302)
        self.assertEqual(
            EventAdminInvite.objects.filter(event=self.event, student=self.grace, status=EventAdminInvite.Status.PENDING).count(),
            1,
        )

        self.client.force_login(self.grace)
        self.assertEqual(self.client.get(reverse("events:edit", args=[self.event.pk])).status_code, 403)
        notes = self.client.get(reverse("notifications:index"))
        self.assertContains(notes, "invited you to manage Library Hours Talk")
        self.assertContains(notes, "Accept")
        self.assertEqual(counts_for(self.grace)["admin_invite_count"], 1)
        self.assertEqual(counts_for(self.ada)["admin_invite_count"], 0)
        self.assertEqual(counts_for(self.linus)["admin_invite_count"], 0)

        invite = EventAdminInvite.objects.get(event=self.event, student=self.grace)
        self.client.post(reverse("events:accept_admin", args=[invite.pk]))
        self.assertEqual(invite.__class__.objects.get(pk=invite.pk).status, EventAdminInvite.Status.ACCEPTED)
        edit = self.client.get(reverse("events:edit", args=[self.event.pk]))
        self.assertEqual(edit.status_code, 200)
        self.client.post(reverse("events:edit", args=[self.event.pk]), {
            "title": "Updated by Grace",
            "date_time": stamp(self.event.date_time),
            "location": "O'Neill Library",
            "description": "Grace edited this.",
        })
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, "Updated by Grace")
        self.assertEqual(self.event.creator, self.ada)

        RSVP.objects.create(event=self.event, student=self.linus)
        managed = self.client.get(self.detail)
        self.assertContains(managed, "1 going")
        self.assertContains(managed, "Edit Event")
        self.assertContains(managed, "Delete Event")
        self.assertNotContains(managed, "Linus Torvalds")
        self.assertNotContains(managed, "Manage Event Admins")
        self.assertNotContains(managed, "Attendees")
        self.assertNotIn("attendees", managed.context)

        self.assertEqual(self.client.get(reverse("events:edit", args=[self.other.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("events:delete", args=[self.other.pk])).status_code, 403)
        self.assertTrue(Event.objects.filter(pk=self.other.pk).exists())

        self.client.force_login(self.ada)
        self.client.post(reverse("events:remove_admin", args=[invite.pk]))
        self.assertFalse(EventAdminInvite.objects.filter(pk=invite.pk).exists())
        self.client.force_login(self.grace)
        self.assertEqual(self.client.get(reverse("events:edit", args=[self.event.pk])).status_code, 403)

    def test_creator_can_cancel_and_students_cannot_invite_themselves_or_duplicates(self):
        self.client.force_login(self.ada)
        self.assertEqual(self.client.post(self.invite_url, {"student": self.ada.pk}).status_code, 302)
        self.assertFalse(EventAdminInvite.objects.exists())

        staff = get_user_model().objects.create_user(username="staff@bc.edu", is_staff=True)
        self.client.post(self.invite_url, {"student": staff.pk})
        self.assertFalse(EventAdminInvite.objects.filter(student=staff).exists())

        self.invite(self.grace)
        invite = EventAdminInvite.objects.get(student=self.grace)
        self.client.force_login(self.linus)
        self.assertEqual(self.client.post(reverse("events:accept_admin", args=[invite.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("events:cancel_admin", args=[invite.pk])).status_code, 403)
        self.assertEqual(invite.__class__.objects.get(pk=invite.pk).status, EventAdminInvite.Status.PENDING)

        self.client.force_login(self.ada)
        self.client.post(reverse("events:cancel_admin", args=[invite.pk]))
        self.assertFalse(EventAdminInvite.objects.filter(pk=invite.pk).exists())
        self.client.force_login(self.grace)
        self.assertEqual(self.client.post(reverse("events:accept_admin", args=[invite.pk])).status_code, 404)
        self.assertEqual(counts_for(self.grace)["admin_invite_count"], 0)

        self.invite(self.grace)
        invite = EventAdminInvite.objects.get(student=self.grace)
        self.client.force_login(self.grace)
        self.client.post(reverse("events:decline_admin", args=[invite.pk]))
        invite.refresh_from_db()
        self.assertEqual(invite.status, EventAdminInvite.Status.DECLINED)
        self.assertEqual(self.client.get(reverse("events:edit", args=[self.event.pk])).status_code, 403)

        self.invite(self.grace)
        invite.refresh_from_db()
        self.assertEqual(invite.status, EventAdminInvite.Status.PENDING)
        self.assertEqual(EventAdminInvite.objects.filter(event=self.event, student=self.grace).count(), 1)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ada)
        self.assertEqual(client.post(self.invite_url, {"student": self.linus.pk}).status_code, 403)


class WhoIsGoingTests(TestCase):
    """Everyone sees the total; only your accepted connections are named (Delivery 6)."""

    def setUp(self):
        from connections.services import connect_users, send_request
        User = get_user_model()
        make = lambda name, first: User.objects.create_user(username=f"{name}@bc.edu", first_name=first, last_name="Eagle")
        self.me = make("me", "Maya")
        self.friend = make("friend", "Felix")
        self.pending = make("pending", "Pia")      # connection request not accepted
        self.stranger = make("stranger", "Sam")
        connect_users(self.me, self.friend)
        send_request(self.me, self.pending)
        host = make("host", "Hana")
        self.event = Event.objects.create(
            title="Concert", date_time=timezone.now() + timedelta(days=2), location="Robsham",
            description="Music", creator=host,
        )
        for student in (self.friend, self.pending, self.stranger):
            RSVP.objects.create(event=self.event, student=student)
        self.client.force_login(self.me)
        self.url = reverse("events:detail", args=[self.event.pk])

    def test_total_and_named_connections(self):
        page = self.client.get(self.url)
        self.assertContains(page, "3 going")
        self.assertContains(page, "Felix Eagle")
        self.assertContains(page, "2 other BC students")
        self.assertNotContains(page, "Pia Eagle")    # pending requests don't count as connections
        self.assertNotContains(page, "Sam Eagle")
        attendance = page.context["attendance"]
        self.assertEqual((attendance["total"], attendance["others"]), (3, 2))
        self.assertEqual(attendance["friends"], [self.friend])

    def test_you_are_listed_and_not_counted_as_other(self):
        RSVP.objects.create(event=self.event, student=self.me)
        attendance = self.client.get(self.url).context["attendance"]
        self.assertTrue(attendance["you_going"])
        self.assertEqual((attendance["total"], attendance["others"]), (4, 2))

    def test_event_list_shows_connections_going(self):
        page = self.client.get(reverse("events:list"))
        self.assertContains(page, "3 going")
        self.assertContains(page, "1 connection")

    def test_list_filters_my_events_past_events_and_a_date(self):
        past = timezone.now() - timedelta(days=2)
        Event.objects.create(
            title="Grace Mixer", date_time=timezone.now() + timedelta(days=4),
            location="Lyons", description="Snacks", creator=self.stranger,
        )
        Event.objects.create(
            title="Maya Reunion", date_time=past, location="Gasson",
            description="Catch up", creator=self.me,
        )
        self.client.force_login(self.me)

        mine = self.client.get(reverse("events:list"), {"mine": "1"})
        self.assertContains(mine, "Maya Reunion")
        self.assertNotContains(mine, "Concert")
        self.assertNotContains(mine, "Grace Mixer")

        older = self.client.get(reverse("events:list"), {"when": "past"})
        self.assertContains(older, "Maya Reunion")
        self.assertNotContains(older, "Concert")
        self.assertNotContains(older, "Grace Mixer")

        day = past.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        on_day = self.client.get(reverse("events:list"), {"date": day})
        self.assertContains(on_day, "Maya Reunion")
        self.assertNotContains(on_day, "Concert")

        both = self.client.get(reverse("events:list"), {"mine": "1", "when": "past", "date": day})
        self.assertContains(both, "Maya Reunion")
        self.assertNotContains(both, "Concert")

        junk = self.client.get(reverse("events:list"), {"date": "not-a-date"})
        self.assertContains(junk, "Concert")
        self.assertContains(junk, "Maya Reunion")

        empty = self.client.get(reverse("events:list"), {"date": "1999-01-01"})
        self.assertContains(empty, "No events match these filters")
        self.assertNotContains(empty, "Maya Reunion")

    def test_empty_event(self):
        RSVP.objects.all().delete()
        page = self.client.get(self.url)
        self.assertContains(page, "0 going")
        self.assertContains(page, "No one has RSVP'd yet")


class EventUpdateTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.host = User.objects.create_user(username="host@bc.edu", first_name="Hana", last_name="Host")
        self.guest = User.objects.create_user(username="guest@bc.edu", first_name="Gus", last_name="Guest")
        self.other = User.objects.create_user(username="other@bc.edu", first_name="Olive", last_name="Other")
        self.when = timezone.now() + timedelta(days=2)
        self.event = Event.objects.create(
            title="Tree Lighting", date_time=self.when, location="Quad",
            description="Bring a coat.", creator=self.host,
        )
        RSVP.objects.create(event=self.event, student=self.guest)
        self.edit = reverse("events:edit", args=[self.event.pk])
        self.detail = reverse("events:detail", args=[self.event.pk])
        self.list = reverse("events:list")
        self.message = reverse("events:message", args=[self.event.pk])

    def edit_payload(self, **overrides):
        payload = {
            "event_type": "individual",
            "title": self.event.title,
            "date_time": stamp(self.event.date_time),
            "location": self.event.location,
            "description": self.event.description,
        }
        payload.update(overrides)
        return payload

    def test_a_real_edit_shows_on_the_event_and_marks_rsvps(self):
        self.client.force_login(self.host)
        response = self.client.post(self.edit, self.edit_payload(location="Stokes"))
        self.assertRedirects(response, self.detail)
        page = self.client.get(self.detail)
        self.assertContains(page, "Location is now Stokes.")
        self.assertNotContains(self.client.get(self.list), "Updated")

        self.client.force_login(self.guest)
        self.assertContains(self.client.get(self.list), "Updated")
        self.client.get(self.detail)
        self.assertNotContains(self.client.get(self.list), "Updated")

        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.list), "Updated")
        self.assertContains(self.client.get(self.detail), "Location is now Stokes.")

    def test_host_can_send_a_note_and_guests_cannot(self):
        self.client.force_login(self.guest)
        self.assertEqual(self.client.post(self.message, {"content": "Bring boots."}).status_code, 403)
        self.assertFalse(self.event.updates.exists())

        self.client.force_login(self.host)
        blank = self.client.post(self.message, {"content": "   "}, follow=True)
        self.assertContains(blank, "Message cannot be empty.")
        sent = self.client.post(self.message, {"content": "<b>Moved inside</b>"}, follow=True)
        self.assertContains(sent, "&lt;b&gt;Moved inside&lt;/b&gt;")
        self.client.force_login(self.guest)
        self.assertContains(self.client.get(self.list), "Updated")

    def test_canceling_an_rsvp_clears_the_update_mark(self):
        self.client.force_login(self.host)
        self.client.post(self.message, {"content": "Doors at 7."})
        self.client.force_login(self.guest)
        self.client.post(reverse("events:cancel_rsvp", args=[self.event.pk]))
        self.assertNotContains(self.client.get(self.list), "Updated")
