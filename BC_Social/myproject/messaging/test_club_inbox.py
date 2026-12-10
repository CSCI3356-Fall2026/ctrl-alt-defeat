from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from clubs.models import Club, ClubMembership, ClubMessage
from landing.models import UserProfile


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class ClubInboxTests(TestCase):
    def setUp(self):
        self.users = []
        for name in ("Alice", "Bob", "Cara"):
            user = get_user_model().objects.create_user(username=name, first_name=name)
            UserProfile.objects.create(user=user, google_id=name, class_year="2027", major="Biology")
            self.users.append(user)
        self.alice, self.bob, self.cara = self.users
        self.club = Club.objects.create(name="Art Club", category="arts", description="Draw together", creator=self.bob)
        ClubMembership.objects.create(club=self.club, user=self.alice, show_on_profile=False)
        ClubMembership.objects.create(club=self.club, user=self.bob, role="admin")
        ClubMessage.objects.create(club=self.club, sender=self.bob, content="Meet at the studio")
        ClubMessage.objects.create(club=self.club, sender=self.bob, content="Bring a sketchbook")
        self.url = reverse("messaging_clubs")
        self.client.force_login(self.alice)

    def test_members_see_preview_member_count_and_unread_without_marking_read(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Art Club")
        self.assertContains(page, "Bring a sketchbook")
        self.assertContains(page, "2 members")
        self.assertContains(page, "2 unread")
        self.assertContains(page, reverse("clubs_chat", args=[self.club.pk]))
        self.assertEqual(page.context["tabs"][-1]["unread"], 2)
        self.client.get(reverse("clubs_chat", args=[self.club.pk]))
        page = self.client.get(self.url)
        self.assertNotContains(page, "2 unread")
        self.assertEqual(page.context["tabs"][-1]["unread"], 0)

    def test_nonmembers_and_former_members_cannot_see_or_open_chat(self):
        self.client.force_login(self.cara)
        self.assertNotContains(self.client.get(self.url), "Art Club")
        self.assertEqual(self.client.get(reverse("clubs_chat", args=[self.club.pk])).status_code, 403)
        self.client.force_login(self.alice)
        ClubMembership.objects.filter(user=self.alice, club=self.club).delete()
        self.assertNotContains(self.client.get(self.url), "Art Club")
        self.assertEqual(self.client.get(reverse("clubs_chat", args=[self.club.pk])).status_code, 403)

    def test_empty_state_and_tab_on_personal_messages(self):
        self.assertContains(self.client.get(reverse("messaging_inbox")), 'href="' + self.url + '"')
        self.client.force_login(self.cara)
        self.assertContains(self.client.get(self.url), reverse("clubs_explore"))
        self.assertNotContains(self.client.get(self.url), "Bring a sketchbook")

    def test_login_required_and_inbox_does_not_accept_posts(self):
        self.assertEqual(self.client.post(self.url, {"content": "Hello"}).status_code, 405)
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), reverse("home") + "?next=" + self.url)
