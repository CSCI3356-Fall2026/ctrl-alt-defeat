"""Access rules and navigation for the authenticated home page."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event
from clubs.models import Club
from landing.models import UserProfile
from landing.views import home_feed_url
from marketplace.models import Category, Listing


class AuthenticatedHomeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="eagle@bc.edu",
            email="eagle@bc.edu",
            first_name="Ada",
            last_name="Lovelace",
        )
        UserProfile.objects.create(
            user=self.user,
            google_id="google-ada",
            class_year="2027",
            major="Computer Science",
        )

    def test_anonymous_visitor_is_sent_to_the_login_page(self):
        response = self.client.get(reverse("feed"), follow=True)
        self.assertEqual(response.redirect_chain[0][1], 302)
        self.assertTrue(response.redirect_chain[0][0].startswith(reverse("home")))
        self.assertContains(response, "Sign in with your BC Google account")
        self.assertNotContains(response, "eb-sidebar")

    def test_incomplete_profile_is_still_sent_to_profile(self):
        profile = self.user.profile
        profile.class_year = ""
        profile.major = ""
        profile.save()
        self.client.force_login(self.user)

        response = self.client.get(reverse("feed"))

        self.assertRedirects(response, reverse("profile"), fetch_redirect_response=False)
        self.assertNotContains(response, "Welcome, Ada", status_code=302)

    def test_complete_profile_sees_home_sections_and_sidebar(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("feed"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Welcome, Ada")
        self.assertContains(response, "Your campus, at a glance")
        self.assertContains(response, "Clubs &amp; communities")
        self.assertContains(response, "No upcoming events yet")
        self.assertContains(response, "No items for sale yet")
        self.assertContains(response, "No clubs yet")
        self.assertContains(response, 'aria-current="page"')
        for url_name in (
            "feed",
            "profile",
            "events:list",
            "messaging_inbox",
            "marketplace_home",
            "coffeechats:mentor_list",
            "logout",
        ):
            self.assertContains(response, f'href="{reverse(url_name)}"')
        self.assertContains(response, ">Home</a>")
        self.assertContains(response, ">Log out</a>")

    def test_post_login_destination_is_the_named_feed(self):
        self.assertEqual(home_feed_url(), reverse("feed"))
        self.assertEqual(reverse("feed"), "/test/")

    def test_saved_events_and_listings_show_without_claiming_rsvp(self):
        Event.objects.create(
            title="Library Hours Talk",
            date_time=timezone.now() + timedelta(days=2),
            location="O'Neill Library",
            description="A short campus talk.",
            creator=self.user,
        )
        category = Category.objects.get(slug="textbooks")
        Listing.objects.create(
            title="Calculus textbook",
            price=Decimal("25.00"),
            category=category,
            description="Lightly used.",
            seller=self.user,
        )
        Listing.objects.create(
            title="Sold lamp",
            price=Decimal("10.00"),
            category=category,
            description="Already gone.",
            seller=self.user,
            is_sold=True,
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("feed"))

        self.assertContains(response, "Library Hours Talk")
        self.assertContains(response, "O&#x27;Neill Library")
        self.assertContains(response, "Calculus textbook")
        self.assertContains(response, "$25.00")
        self.assertContains(response, "Textbooks")
        self.assertNotContains(response, "Sold lamp")
        self.assertNotContains(response, "You are attending")
        self.assertContains(response, "Open an event for details and RSVP")

    def test_public_landing_page_is_unchanged(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Sign in with your BC Google account")
        self.assertNotContains(response, "eb-sidebar")
        self.assertNotContains(response, "Club and community posts")


class HomeIntegrationTests(TestCase):
    def setUp(self):
        AuthenticatedHomeTests.setUp(self)

    def test_home_shows_linked_upcoming_events_in_eastern_time(self):
        future = timezone.now() + timedelta(days=10)
        event = Event.objects.create(
            title="Future campus talk", date_time=future, location="Campus",
            description="A talk", creator=self.user,
        )
        Event.objects.create(
            title="Past campus talk", date_time=timezone.now() - timedelta(days=1),
            location="Campus", description="Already finished", creator=self.user,
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, f'href="{reverse("events:detail", args=[event.pk])}"')
        self.assertNotContains(response, "Past campus talk")
        self.assertNotContains(response, " UTC")
        from zoneinfo import ZoneInfo
        self.assertContains(response, future.astimezone(ZoneInfo("America/New_York")).tzname())

    def test_home_shows_real_clubs_and_available_listing_links(self):
        club = Club.objects.create(name="Campus Artists", category="arts", description="Make art", creator=self.user)
        listing = Listing.objects.create(title="Available desk", description="Works", price=20, category=Category.objects.first(), seller=self.user)
        self.client.force_login(self.user)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "Campus Artists")
        self.assertContains(response, f'href="{reverse("clubs_detail", args=[club.pk])}"')
        self.assertContains(response, f'href="{reverse("listing_detail", args=[listing.pk])}"')
        self.assertNotContains(response, "placeholder")
        self.assertNotContains(response, "does not personalize")

    def test_empty_home_provides_actions_without_creating_sample_content(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("feed"))
        for name in ("events:create", "clubs_create", "create_listing", "clubs_explore"):
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertFalse(Event.objects.exists())
        self.assertFalse(Club.objects.exists())
        self.assertFalse(Listing.objects.exists())


class HomeDashboardTests(TestCase):
    def setUp(self):
        AuthenticatedHomeTests.setUp(self)
        self.other = User.objects.create_user(username="other-eagle", first_name="Jordan")
        self.client.force_login(self.user)

    def test_previews_are_private_escaped_and_do_not_mark_messages_read(self):
        from messaging.models import Message
        own = Message.objects.create(sender=self.other, recipient=self.user, content="<script>Message for Ada</script>")
        stranger = User.objects.create_user(username="stranger")
        Message.objects.create(sender=self.other, recipient=stranger, content="Another student's private message")
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "&lt;script&gt;Message for Ada&lt;/script&gt;")
        self.assertNotContains(response, "Another student&#x27;s private message")
        self.assertContains(response, f'href="{reverse("messaging_conversation", args=[self.other.pk])}?category=connections"')
        self.assertContains(response, "1 new")
        own.refresh_from_db()
        self.assertFalse(own.is_read)

    def test_coffee_requests_and_marketplace_messages_are_in_correct_panels(self):
        from coffeechats.models import MentorProfile, current_senior_class_year
        from coffeechats.services import request_chat
        from messaging.models import Conversation, Message
        mentor = MentorProfile.objects.create(user=self.other, class_year=current_senior_class_year(), majors="CS")
        request_chat(self.user, mentor, "Could we talk about internships?")
        market = Conversation.between(self.user, self.other, category="marketplace")
        Message.objects.create(sender=self.other, recipient=self.user, conversation=market, content="The desk is available")
        response = self.client.get(reverse("feed"))
        self.assertEqual([chat.category for chat in response.context["recent_messages"]], ["marketplace"])
        self.assertEqual([chat.category for chat in response.context["coffee_messages"]], ["coffee_chats"])
        self.assertContains(response, "Pending request")
        self.assertContains(response, "Could we talk about internships?")
        self.assertContains(response, f'href="{reverse("messaging_conversation", args=[self.other.pk])}?category=coffee_chats"')

    def test_deleted_messages_and_cleared_threads_stay_off_dashboard(self):
        from messaging.models import Message
        from messaging.services import hide_message, clear_conversation
        message = Message.objects.create(sender=self.other, recipient=self.user, content="Hidden note")
        hide_message(message, self.user)
        self.assertNotContains(self.client.get(reverse("feed")), "Hidden note")
        Message.objects.create(sender=self.other, recipient=self.user, content="Cleared note")
        clear_conversation(message.conversation, self.user)
        self.assertNotContains(self.client.get(reverse("feed")), "Cleared note")

    def test_attending_upcoming_events_are_labelled(self):
        from events.models import RSVP
        event = Event.objects.create(title="Career fair", date_time=timezone.now()+timedelta(days=1), creator=self.other, location="Campus", description="Meet employers")
        RSVP.objects.create(event=event, student=self.user)
        self.assertContains(self.client.get(reverse("feed")), "Going")
