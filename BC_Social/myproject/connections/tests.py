from decimal import Decimal

from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import RequestFactory, TestCase
from django.urls import reverse

from marketplace.models import Category, Listing

from . import services
from .models import Connection


class ConnectionRuleTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice")
        self.bob = User.objects.create_user(username="bob")

    def test_request_then_accept(self):
        connection = services.send_request(self.alice, self.bob)
        self.assertFalse(services.are_connected(self.alice, self.bob))
        services.accept_request(connection, self.bob)
        self.assertTrue(services.are_connected(self.alice, self.bob))
        self.assertTrue(services.are_connected(self.bob, self.alice))

    def test_decline(self):
        connection = services.send_request(self.alice, self.bob)
        services.decline_request(connection, self.bob)
        self.assertFalse(services.are_connected(self.alice, self.bob))

    def test_only_the_recipient_can_answer(self):
        connection = services.send_request(self.alice, self.bob)
        with self.assertRaises(services.ConnectionRuleError):
            services.accept_request(connection, self.alice)
        carol = get_user_model().objects.create_user(username="carol")
        with self.assertRaises(services.ConnectionRuleError):
            services.accept_request(connection, carol)

    def test_cannot_answer_twice(self):
        connection = services.send_request(self.alice, self.bob)
        services.decline_request(connection, self.bob)
        with self.assertRaises(services.ConnectionRuleError):
            services.accept_request(connection, self.bob)

    def test_no_self_or_inactive_requests(self):
        with self.assertRaises(services.ConnectionRuleError):
            services.send_request(self.alice, self.alice)
        self.bob.is_active = False
        self.bob.save()
        with self.assertRaises(services.ConnectionRuleError):
            services.send_request(self.alice, self.bob)

    def test_duplicate_requests_dont_create_rows(self):
        services.send_request(self.alice, self.bob)
        services.send_request(self.alice, self.bob)
        self.assertEqual(Connection.objects.count(), 1)

    def test_requesting_back_accepts(self):
        services.send_request(self.alice, self.bob)
        services.send_request(self.bob, self.alice)
        self.assertEqual(Connection.objects.count(), 1)
        self.assertTrue(services.are_connected(self.alice, self.bob))

    def test_declined_sender_sees_pending_and_cannot_resend(self):
        connection = services.send_request(self.alice, self.bob)
        services.decline_request(connection, self.bob)
        self.assertEqual(services.status_between(self.alice, self.bob), services.REQUEST_SENT)
        services.send_request(self.alice, self.bob)
        connection.refresh_from_db()
        self.assertEqual(connection.status, Connection.Status.DECLINED)

    def test_person_who_declined_can_reach_out_later(self):
        connection = services.send_request(self.alice, self.bob)
        services.decline_request(connection, self.bob)
        self.assertEqual(services.status_between(self.bob, self.alice), services.NOT_CONNECTED)
        services.send_request(self.bob, self.alice)
        self.assertEqual(services.status_between(self.alice, self.bob), services.REQUEST_RECEIVED)
        self.assertEqual(Connection.objects.count(), 1)

    def test_cancel_and_remove(self):
        connection = services.send_request(self.alice, self.bob)
        with self.assertRaises(services.ConnectionRuleError):
            services.cancel_request(connection, self.bob)
        services.cancel_request(connection, self.alice)
        self.assertFalse(Connection.objects.exists())
        services.connect_users(self.alice, self.bob)
        self.assertTrue(services.remove_connection(self.bob, self.alice))
        self.assertFalse(services.are_connected(self.alice, self.bob))

    def test_connect_users_upgrades_a_pending_request(self):
        services.send_request(self.alice, self.bob)
        services.connect_users(self.bob, self.alice)
        self.assertEqual(Connection.objects.count(), 1)
        self.assertTrue(services.are_connected(self.alice, self.bob))

    def test_lists_and_counts(self):
        carol = get_user_model().objects.create_user(username="carol")
        services.connect_users(self.alice, self.bob)
        services.send_request(carol, self.alice)
        self.assertEqual(list(services.connections_of(self.alice)), [self.bob])
        self.assertEqual(services.pending_request_count(self.alice), 1)
        self.assertEqual(list(services.outgoing_requests(carol))[0].to_user, self.alice)


class ConnectionViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create_user(username="alice@bc.edu", email="alice@bc.edu", first_name="Alice")
        self.bob = User.objects.create_user(username="bob@bc.edu", email="bob@bc.edu", first_name="Bob")
        self.client.force_login(self.alice)

    def test_send_accept_flow(self):
        self.client.post(reverse("connections:send_request", args=[self.bob.pk]))
        connection = Connection.objects.get()
        self.client.force_login(self.bob)
        page = self.client.get(reverse("connections:index"))
        self.assertContains(page, "Alice")
        self.client.post(reverse("connections:accept", args=[connection.pk]))
        self.assertTrue(services.are_connected(self.alice, self.bob))

    def test_cannot_accept_your_own_request_through_the_url(self):
        self.client.post(reverse("connections:send_request", args=[self.bob.pk]))
        connection = Connection.objects.get()
        self.client.post(reverse("connections:accept", args=[connection.pk]))
        self.assertFalse(services.are_connected(self.alice, self.bob))

    def test_actions_require_post_and_login(self):
        self.assertEqual(self.client.get(reverse("connections:send_request", args=[self.bob.pk])).status_code, 405)
        self.client.logout()
        self.client.post(reverse("connections:send_request", args=[self.bob.pk]))
        self.assertFalse(Connection.objects.exists())

    def test_next_redirect_stays_on_site(self):
        response = self.client.post(
            reverse("connections:send_request", args=[self.bob.pk]), {"next": "https://evil.example.com/"},
        )
        self.assertRedirects(response, reverse("connections:index"), fetch_redirect_response=False)
        response = self.client.post(reverse("connections:remove", args=[self.bob.pk]), {"next": "/marketplace/"})
        self.assertEqual(response.url, "/marketplace/")

    def test_search_finds_students_with_status(self):
        response = self.client.get(reverse("connections:index"), {"q": "bob"})
        self.assertEqual(response.context["results"][0]["status"], services.NOT_CONNECTED)
        self.assertNotContains(self.client.get(reverse("connections:index"), {"q": "alice"}), "alice@bc.edu</p>")


class ContactSellerTests(TestCase):
    """The Marketplace "Contact Seller" flow: request with the listing attached, then message."""

    def setUp(self):
        User = get_user_model()
        self.buyer = User.objects.create_user(username="buyer", first_name="Buyer")
        self.seller = User.objects.create_user(username="seller", first_name="Seller")
        self.listing = Listing.objects.create(
            title="Mini fridge", price=Decimal("40"), category=Category.objects.first(),
            description="Cold", seller=self.seller,
        )
        self.factory = RequestFactory()

    def render_button(self, viewer, other=None):
        request = self.factory.get(f"/marketplace/{self.listing.pk}/")
        request.user = viewer
        return Template(
            "{% load connection_tags %}{% message_button other listing=listing label='Contact Seller' %}"
        ).render(Context({"request": request, "other": other or self.seller, "listing": self.listing}))

    def test_button_changes_with_status(self):
        self.assertIn("Contact Seller", self.render_button(self.buyer))
        self.assertIn(f'name="listing" value="{self.listing.pk}"', self.render_button(self.buyer))
        services.send_request(self.buyer, self.seller, listing=self.listing)
        self.assertIn("Request sent", self.render_button(self.buyer))
        self.assertIn("Accept request", self.render_button(self.seller, other=self.buyer))
        services.connect_users(self.buyer, self.seller)
        html = self.render_button(self.buyer)
        self.assertIn(reverse("messaging_conversation", args=[self.seller.pk]) + f"?listing={self.listing.pk}", html)

    def test_request_keeps_listing_and_seller_sees_it(self):
        self.client.force_login(self.buyer)
        self.client.post(
            reverse("connections:send_request", args=[self.seller.pk]), {"listing": self.listing.pk},
        )
        self.assertEqual(Connection.objects.get().listing, self.listing)
        self.client.force_login(self.seller)
        self.assertContains(self.client.get(reverse("connections:index")), "About your listing: Mini fridge")

    def test_listing_must_belong_to_the_person_asked(self):
        other = get_user_model().objects.create_user(username="other")
        self.client.force_login(self.buyer)
        self.client.post(reverse("connections:send_request", args=[other.pk]), {"listing": self.listing.pk})
        self.assertIsNone(Connection.objects.get().listing)

    def test_no_button_on_your_own_listing(self):
        self.assertEqual(self.render_button(self.seller).strip(), "")


class SuggestionsAndDemoDataTests(TestCase):
    def test_page_suggests_unconnected_students_without_searching(self):
        User = get_user_model()
        me = User.objects.create_user(username="me", first_name="Me")
        friend = User.objects.create_user(username="friend", first_name="Friend")
        new = User.objects.create_user(username="new", first_name="New")
        services.connect_users(me, friend)
        self.client.force_login(me)
        people = [r["person"] for r in self.client.get(reverse("connections:index")).context["results"]]
        self.assertEqual(people, [new])

    def test_seed_demo_sets_up_a_demo_and_accepts(self):
        import tempfile
        from django.core.management import call_command
        from django.test import override_settings
        from clubs.models import Club, ClubMembership
        from coffeechats.models import CoffeeChatRequest, MentorProfile
        from landing.models import UserProfile
        from marketplace.models import Listing
        from messaging.services import conversations_for
        User = get_user_model()
        me = User.objects.create_user(username="me@bc.edu", email="me@bc.edu")
        UserProfile.objects.create(user=me, google_id="real", class_year="2027", major="CS")
        my_mentor = MentorProfile.objects.create(user=me, class_year=2027, majors="CS")
        quiet = open("/dev/null", "w")

        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            call_command("seed_demo", email="me@bc.edu", stdout=quiet)
            call_command("seed_demo", email="me@bc.edu", stdout=quiet)  # safe to repeat

            # Connections: 3 seeded + Lucas (accepted coffee chat); 2 requests waiting.
            self.assertEqual(services.connections_of(me).count(), 4)
            self.assertEqual(services.pending_request_count(me), 2)
            # Messaging: something in every tab.
            for category in ("connections", "marketplace", "coffee_chats"):
                self.assertTrue(conversations_for(me, category=category), category)
            # Marketplace and clubs, with photos.
            others = Listing.objects.exclude(seller=me)
            self.assertEqual(others.count(), 8)
            self.assertTrue(all(listing.photos.exists() for listing in others))
            self.assertEqual(Club.objects.count(), 6)
            self.assertEqual(ClubMembership.objects.filter(user=me).count(), 2)
            # Coffee chats: one pending and one accepted request from me, two waiting for me.
            mine = CoffeeChatRequest.objects.filter(student=me)
            self.assertEqual(sorted(mine.values_list("status", flat=True)), ["accepted", "pending"])
            self.assertEqual(CoffeeChatRequest.objects.filter(mentor=my_mentor, status="pending").count(), 2)
            self.assertTrue(all(u.profile.is_complete for u in User.objects.exclude(pk=me.pk)))
            # Events: all upcoming, with RSVPs; one I'm going to and one I host.
            from django.utils import timezone
            from events.models import Event, RSVP
            self.assertEqual(Event.objects.count(), 6)
            self.assertFalse(Event.objects.filter(date_time__lte=timezone.now()).exists())
            self.assertEqual(RSVP.objects.filter(student=me).count(), 1)
            mine_hosted = Event.objects.get(creator=me)
            self.assertEqual(mine_hosted.rsvps.count(), 3)
            self.assertTrue(all(event.image for event in Event.objects.all()))

            stranger = User.objects.get(email="zoekim@bc.edu")
            services.send_request(me, stranger)
            call_command("seed_demo", email="me@bc.edu", accept=True, stdout=quiet)
            self.assertTrue(services.are_connected(me, stranger))
            self.assertTrue(me.received_messages.filter(sender=stranger).exists())
            self.assertFalse(mine.filter(status="pending").exists())  # Chloe accepted too

            call_command("seed_demo", clear=True, stdout=quiet)
            self.assertEqual(list(User.objects.all()), [me])
            self.assertFalse(Club.objects.exists())
