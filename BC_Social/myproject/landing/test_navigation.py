"""Access rules and navigation for the authenticated home page."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event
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
        self.assertContains(response, "Campus activity")
        self.assertContains(response, "Club and community posts")
        self.assertContains(response, "No events have been posted yet")
        self.assertContains(response, "No listings yet")
        self.assertContains(response, "not part of Eagle Bridge yet")
        self.assertContains(response, 'aria-current="page"')
        for url_name in (
            "feed",
            "profile",
            "events:preview",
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
        self.assertContains(response, "RSVP is not available")

    def test_public_landing_page_is_unchanged(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Sign in with your BC Google account")
        self.assertNotContains(response, "eb-sidebar")
        self.assertNotContains(response, "Club and community posts")
