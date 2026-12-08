"""Viewing another student's profile: connections only, and only if they share it."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clubs.models import Club, ClubMembership
from connections.models import Connection
from connections.services import connect_users
from landing.models import UserProfile


class StudentProfilePageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.me = User.objects.create_user(username="me@bc.edu", first_name="Mia", last_name="Me")
        self.friend = User.objects.create_user(username="fr@bc.edu", first_name="Finn", last_name="Friend")
        self.stranger = User.objects.create_user(username="st@bc.edu", first_name="Sam", last_name="Stranger")
        UserProfile.objects.create(user=self.me, google_id="me", class_year="2027", major="CS")
        self.friend_profile = UserProfile.objects.create(
            user=self.friend, google_id="fr", class_year="2026", major="Economics", major2="Math",
            bio="I run the chess club.", interests="Chess,Running",
        )
        UserProfile.objects.create(user=self.stranger, google_id="st", class_year="2028", major="Biology",
                                   bio="Stranger bio")
        connect_users(self.me, self.friend)
        chess = Club.objects.create(name="Chess Club", category="academic", description="x", creator=self.friend)
        secret = Club.objects.create(name="Secret Society", category="academic", description="x", creator=self.friend)
        ClubMembership.objects.create(user=self.friend, club=chess)
        ClubMembership.objects.create(user=self.friend, club=secret, show_on_profile=False)
        self.client.force_login(self.me)

    def url(self, user):
        return reverse("student_profile", args=[user.pk])

    def test_connection_sees_bio_photo_and_details(self):
        self.friend_profile.picture = "https://example.com/finn.jpg"
        self.friend_profile.save()
        page = self.client.get(self.url(self.friend))
        self.assertContains(page, "Finn Friend")
        self.assertContains(page, "I run the chess club.")
        self.assertContains(page, "https://example.com/finn.jpg")
        self.assertContains(page, "Class of 2026")
        self.assertContains(page, "Economics &amp; Math")
        self.assertContains(page, "Running")
        self.assertContains(page, "Chess Club")
        self.assertNotContains(page, "Secret Society")

    def test_hidden_profile_is_private_even_to_connections(self):
        self.friend_profile.profile_visible = False
        self.friend_profile.save()
        page = self.client.get(self.url(self.friend))
        self.assertContains(page, "This profile is private")
        self.assertNotContains(page, "I run the chess club.")

    def test_non_connections_and_pending_requests_see_private(self):
        self.assertNotContains(self.client.get(self.url(self.stranger)), "Stranger bio")
        Connection.objects.create(from_user=self.me, to_user=self.stranger)
        page = self.client.get(self.url(self.stranger))
        self.assertContains(page, "This profile is private")
        self.assertNotContains(page, "Stranger bio")

    def test_own_page_is_a_preview(self):
        page = self.client.get(self.url(self.me))
        self.assertContains(page, "This is how your connections see your profile")

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(self.url(self.friend))
        self.assertEqual(response.status_code, 302)

    def test_connections_page_and_chat_link_to_profile(self):
        href = f'href="{self.url(self.friend)}"'
        self.assertContains(self.client.get(reverse("connections:index")), href)
        self.assertContains(self.client.get(reverse("messaging_conversation", args=[self.friend.pk])), href)

    def test_profile_form_saves_visibility_setting(self):
        data = {"class_year": "2027", "major": "CS", "profile_visible_shown": "1"}
        self.client.post(reverse("profile"), data)
        self.assertFalse(UserProfile.objects.get(user=self.me).profile_visible)
        self.client.post(reverse("profile"), {**data, "profile_visible": "on"})
        self.assertTrue(UserProfile.objects.get(user=self.me).profile_visible)

    def test_other_profile_posts_leave_visibility_alone(self):
        UserProfile.objects.filter(user=self.me).update(profile_visible=False)
        self.client.post(reverse("profile"), {"class_year": "2027", "major": "CS"})
        self.assertFalse(UserProfile.objects.get(user=self.me).profile_visible)
